# Abbreviations are checked against the manuscript, not against a style guide

G14 is the first check on the language itself, and it is built on one distinction. Whether
"ROR" has to be defined is a question about a journal: one house style expands "CI" and
another lets it stand. Whether "ROR" *was* defined, where, how many times, and whether
anything used it afterwards are questions about the manuscript, and they have the same
answers in any field. The gate asks only the second kind:

- `abbreviation-used-before-defined`: the short form appears above the sentence that
  defines it;
- `abbreviation-redefined`: it is defined a second time, or as two different things;
- `abbreviation-unused`: it is defined and nothing uses it afterwards, a question where a
  digit is in the form (below);
- `abbreviation-undefined`: short forms are used and never defined, one question to the
  author for the paper (decision 30, below).

**A definition is read by its shape.** A long form with the short form in brackets after
it, or the short form with the long form in brackets, where the letters of the short form
can be found in order in the long one and the first of them begins a word. That is Schwartz
and Hearst's rule (Pac Symp Biocomput 2003;8:451-62), written out here in thirty lines
because a gate that runs in CI should not take a dependency for them. The short form may
also stand in square brackets, "hazard ratio [HR]", which is how a journal writes a
definition inside a parenthesis. Two more shapes come from real papers, read by the same
letters: the short form closing a bracket after a semicolon or a comma, its long form
before the separator inside the bracket, "(i.e. time to task failure; TTF)"; and the short
form after a dash with a space on either side, a hyphen, an en dash or an em dash, or "--"
and "---" as pandoc's smart dashes are typed, a no-break space counting as a space, its long
form before the dash, "Basic Payment Scheme – BPS". A dash defines only where the short
form ends its clause: where a stop, a semicolon, a closing bracket of either kind, a table
cell's bar, a comma, a colon or a closing spaced dash and a word, or a hard line break
follow it, or the end of its paragraph or of the text does, past spaces and no-break
spaces, past a closing quote or emphasis mark, "**… – BPS**.", and past a citation, which
is no more words of the sentence: a bracket the mask has blanked, `[@key]`, one of
numbers, commas and dashes, "[12]", a superscript number, "^3^", and LaTeX's
`~\cite{key}`, which its view blanks. A list item's line ends the clause where the line
ends, so a list written long form first, "- Basic Payment Scheme – BPS" over "- Common
Agricultural Policy – CAP", defines each entry; `\item` opens such a line in LaTeX. The
item ends there only where the next line is no continuation of it: a blank line, another
item's, a heading, or LaTeX's next `\item` or `\end`. A hard-wrapped item goes on, as a
paragraph does. A line with a marker is an item's where the next line is an item of the
same kind, the same bullet or the same delimiter after a number, or in a list that opens
its block, with a marker or indented, or opens under a lead-in line ending in a colon, the
lines between being the items above it, their indented lines and their lazy
continuations; each line is read through a block quote's `>`. So a list straight under a
lead-in line, "The schemes were:" over "* Basic Payment Scheme – BPS" and "* Common
Agricultural Policy – CAP", with any marker, defines each entry, and a prose line in the
middle of a paragraph that opens "2020) " or "3. " is no item (round 2 of #643, rounds 1
and 2 of #662). A hard
line break is a backslash or two spaces before the line's end, as pandoc reads them, and as
LaTeX's view leaves `\\`. "Basic Payment Scheme – BPS, which pays farmers", "… – BPS:
farmers received it", "… – BPS [@ec2013]." and "… – BPS – replaced the SPS" define. A
statistic after a dash goes on past its short form, and defines nothing, whatever follows:
"higher in older people – OR 1.52", "– OR: 1.52", "– OR [95% CI 1.1–2.0] 1.52", "– OR ≈
1.52", "– OR of 1.52" and "– OR – 1.52" give the odds ratio's value, and "– RDP
(2014–2020)" is not read. A value bound to the results stands where the number would, and
is read as one, though the mask blanks it: "– OR {{results.or}}.", "– OR:
{{results.or}}", "– OR, {{results.or}}", "– OR – {{results.or}}", "– OR {{lit.key}}" and
LaTeX's "– OR \mg{results.or}" and "– OR~\mg{results.or}", its tie a space, define nothing
(round 2 of #643). Only a binding that prints a value is one, a namespace of
`VALUE_NAMESPACES` in `text/placeholders.py`: an anchor, `{{method.step}}`, prints nothing,
and a pointer, `{{ref.table.key}}`, prints "Table 2", so "– BPS {{method.payments}}."
defines (round 1 of #662).
This replaced, on the author's decision of 2026-11-12, the list of statistic shapes #623
had gathered, which each new shape got past. A single line break inside a paragraph,
hard-wrapped text, is read as a space: "– OR" with "1.52" on the next line defines nothing,
and "– BPS" with "which pays" on the next line has a word after it and no comma, so defines
nothing. A stop before a digit is a decimal point, "– OR .52", and ends nothing. The
definitions this misses, and the statistics it still reads as one, are in Known gaps. A
bracket is read otherwise, as before: "the signal detection
ratio (SDR, 2.4)" defines. A hyphen with
no space joins a word. The short form in a definition may be anything with two
capitals, or one that is not the capital of a word (`mL`), or a capital and a digit. A
plural defines its singular: `RORs` defines `ROR`, and `mAbs` after "monoclonal antibodies"
defines `mAb`.

A bracket that gives a statistic is no definition. A short form followed by an equals sign
or a number, "(HR 1.32, 95% CI ...)" or "(MAP = 90 mmHg)", defines nothing, whatever the
words before it: "a higher risk (HR 1.32, ...)" begins with the letters of HR, and read as
a definition it was a second one after "the hazard ratio (HR)", or the only one where the
manuscript never defined HR. A short form followed by a colon is read as any other, by its
letters, exactly as before: "reporting odds ratio (ROR: 3.84)" defines, as pharmacovigilance
writes a first estimate, and so do "creatinine clearance (CrCl: 58 mL/min)", "Hamilton
Depression Rating Scale (HAM-D: 18)" and "the hazard ratio for death (HR: 1.3)", whose
letters are not one per word or whose last word does not hold the short form's last letter. Two attempts to tell a
statistic after a colon from a definition by its words, by their initials and then by the
last word, each dropped definitions like these, so a colon is left as it was and its
lookalikes are a Known gap.

And a long form takes no letter from inside a bracket it opens. In "(WSE1) and 40 (12.5%)
had a second WSE (WSE2)" the `2` of WSE2 is found only in "(12.5%)", and nothing is
defined. Where the nearest letter is inside such a bracket and another stands before it,
the bracket is passed over: the `S` of "Hospital Anxiety and Depression Scale (French
version) (HADS)" is the one of "Scale", and the `I` of "body mass index (in kg/m2) (BMI)"
the one of "index". A long form may close a bracket whose first item, up to a semicolon or
a comma, is a part its short form opens with, "warning score (WSE) at 1 hour (WSE1)", where
WSE1 is the WSE at one hour, or "(HADS; Zigmond and Snaith, 1983) Anxiety subscale
(HADS-A)", and hold a whole one none of its letters is in, "adjusted (for age) relative risk
(aRR)". Both rules come from manuscripts written in Word. So may one close a bracket a
hyphen follows, a hyphen proper or a non-breaking one among them, which is part of a word,
"terminal deoxynucleotidyl transferase (TdT)-mediated dUTP nick-end labeling (TUNEL)", read
from the `T` of "TdT" on, unless an item of the bracket is the short form itself, "(KO,
S199AzF)-HIS tag (S199AzF)". What the bracket holds is read from where it opens, so "(the
WSE) at 1 hour (WSE1)" defines nothing. A long form that closes any other bracket it does
not open is none, and so is one that closes a second: "20.6 mg (M1) to 21.5 mg (M2)" reads
the letters of M2 back across the bracket of M1, to "M1) to 21.5 mg", and with two such
pairs M2 was reported as given another meaning (the real-paper corpus, row 4 of window C: 20
false findings and no true one over every judged set). A bracket closing at the long form's
end closes one opened before it, "(mean arterial pressure) (MAP)", and one the long form
opens is left for the short form's bracket to close, "visual analogue scale (in mm (VAS))".

In text read from a PDF, a word broken at a line's end is the same word. pdftotext prints it
as its first part, a hyphen, the line's end and the rest, "Chlamydia trachoma-\ntis", and
the long form G14 reads joins its words with a space, "trachoma- tis", so a definition given
again across such a break read as another meaning (the real-paper corpus, row 7 of window
C). pdftotext prints a compound broken at its own hyphen, "self-\nreported", the same way,
and nothing in the text tells the two apart, so a long form with such breaks is compared as
read, each break a hyphen, and with each way of joining its first four: two long forms give
the same meaning where any readings of them do. The long form's breaks are read where it
stands, the occurrence of its words that ends nearest before its short form, or for a long
form after it, the one that starts nearest after it. A hyphen and a space typed in a line is
no break, and the long form shown in a message is the one read. In text from every format, a
hyphen proper (U+2010) and a non-breaking hyphen (U+2011) are read as a hyphen-minus is,
wherever they stand, so "self‐reported" and "self-reported" give one meaning in a Word paper
too (round 1 of #784); otherwise Word, LaTeX and Markdown are compared as before.

**An abbreviation nobody defined is read by its capitals.** A word met with no definition
is taken for one only when two capitals stand side by side, which keeps `McNemar`,
`DeLong` and `PhD` out of the report. Three things with two capitals together are not
abbreviations and are left alone. A numeral, `II` to `XXXIX`. A registration or accession
number, letters and then five digits or more: `NCT01234567`. And a chemical formula: a
word that reads from end to end as element symbols and their counts, with a count
somewhere. The count is what tells the two apart. `CO2`, `H2SO4` and `NaHCO3` are formulas;
`CO`, `CI` and `HCV` spell elements too and are abbreviations, and so, for the gate, are
`HCl` and `NaOH`, because nothing distinguishes them from `PCa` (prostate cancer) and `SCr`
(serum creatinine), which the first version of this rule let through as formulas. A count
is from two to twelve: nobody writes a count of one, which keeps `HSV1` in the report, and
none runs to fifty, which keeps `IC50`. A count typeset as pandoc's subscript, `CO~2~`, or
in subscript digits, is read as the count it is. A time of day is not read either:
`11:00AM` is the words `11` and `00AM`, and `10:00 PM` holds a `PM`.

**A hyphenated word is one abbreviation where it reads as one.** `SARS-CoV-2` is read
whole when it is defined or known, and so is a name that holds an ordinary word:
`RNA-seq`, `non-HDL-C`. Where nothing in it is defined or known, it is reported whole,
under the name its definition would give it: `LC-MS` and not `LC` and `MS`, `KEYNOTE-189`
and not `KEYNOTE`. An ordinary word joined on is then no part of it: `ROR-based` is `ROR`.
The defined or known name is looked for first. The second review found the order reversed:
the word was split at `seq` before `RNA-seq` was looked for, and its definition was
reported as unused. A name that opens with an ordinary word is looked for with that word's
capital lowered as well, because it takes one at the start of a sentence: `Non-HDL-C` is
`non-HDL-C`. The capitals of the name itself are never folded, so `Rna-seq` is not
`RNA-seq`.

**A stop inside a word joins its parts as a hyphen does.** A French paper names the
"Licence avec Accès Santé (L.AS)" and uses L.AS throughout; read at its stop it was `AS`,
used eight times and never defined (the author's paper, 2026-11-10). A word now runs over a
stop that a letter follows, in the text, in a bracket's short form and in a glossary's
entry, and its parts are read as a hyphenated word's are: `L.AS` defined is used whole, and
undefined is reported whole. A sentence typed on with no space after its stop leaves its
abbreviation alone, since the word after it is an ordinary one: `KAP.The` is `KAP`; and a
definition after one, "rose.ROR (reporting odds ratio)", is read from the last stop. A stop
before a digit, a raised or lowered one too, joins nothing, so a reference number typed on,
"GDPR.12", leaves GDPR, and "BA.1" and "1.5" read as before (round 1 of #612); so does a
stop before "A" or "I" alone, "the ICU.A total" (round 2). "U.S." holds no abbreviation,
one letter to a part, as before. A stop at a word's end
is never part of it.

**Three texts are read apart, because each is read apart.** The abstract is indexed and read
without the paper, so it defines what it uses. The main text does not inherit from the
abstract, and says so when that is the reason for a finding. The supplement is read after
the paper, so it inherits the main text's definitions and nothing else. Files are read in
the order the build prints them, and a file that opens without a heading continues the
section the one before it ended in.

**An Abstract is found where no heading says "Abstract" alone** (the author, 2026-11-29, "All
three": 19 definitions judged given twice in the real-paper corpus, which a reader would
not call so). G14 alone reads these: the audit's Abstract against the Results, G4 and the
journal's profile keep to the section named "Abstract" (`names_abstract`).

- A heading with the word in it, or its name in another language (`names_other_abstract`):
  "Translational Abstract", "Graphical abstract", "Resumen", "Résumé (French)", the word with
  one to three words before it and nothing after. "Title and abstract screening" is a
  section of the Methods, and "Summary" stays the main text's. Each is a text of its own,
  read apart from the paper's Abstract as well, so a definition is owed and given once in
  each, and one short form stands for the long form of each language. A finding there says
  "in the abstract", and its key names the heading, "EAP@translational abstract". In a PDF's
  text, which has only the headings the audit knows, a line alone that is such a name opens
  one, to the end of its keywords' line in any of the languages, within 600 words and with
  no heading between: a "Visual Abstract" that labels a figure opens none. The word under
  a heading that names a section, "## Generated abstract" under "# Methods", is a part of it.
- In LaTeX, a line that is only a bold or a centred "Abstract" before the first heading, to
  the Introduction's title, a heading or typed the same way, within 600 words, where that is
  the next title (the author, 2026-11-30, "Strict rule"). Where another heading or a file
  input comes first, or words set as a title's are, in bold, in small capitals, underlined or
  centred, "{\bf Background}" or a sentence's first words, nothing says where the Abstract
  ends, and the paper is read as before.
- In a PDF in which no heading names an Abstract, the text before the Introduction, its
  keywords among it, or, where no heading names the Introduction, the text before the
  keywords. Headings an Abstract has as its own parts may stand before either. Where the
  Abstract's first line is, nothing says, so the title page's lines are read with it: there
  are short forms of institutions among them, so a form the main text defines or uses is
  not unused there, and no definition or use of it there counts for the main text.

**What is not a sentence is not read.** Listings, comments, bindings, citation keys and
link targets go with `mask`, and inline code, equations, image captions, front matter and
headings go after them: a heading in capitals is not an abbreviation. Nor is one typed as
a paragraph in bold: a manuscript converted from Word has a heading only where a heading
style was used, and "**ABSTRACT**" or "**TITLE PAGE**" is a paragraph. So in a paragraph
set entirely in bold whose letters are all capitals, and in a cell of a table's header row
whose letters are ("MODEL 1"), nothing is reported as undefined; what the manuscript
defines is still used there. A cell of a grid table's header that runs over several lines
is read whole. A plain paragraph in capitals that is only a section's name, numbered or
not, "2. DISCUSSION" or "ABSTRACT", is a heading too, as a paper typed in Word has its
headings in plain capitals; the names are the closed list a title standing alone is read by
(`text/section_names.py`, `SECTION_NAMES`). A table's body is not a heading, since its rows
name what they count, `COPD` and `CKD` in a baseline table, nor is any other plain
paragraph or a list item in capitals.
A reference list is not read at all. In a contributions, acknowledgements, funding or competing-interests
section, capitals are people and institutions, so nothing there is reported as undefined,
and a funder named once with its acronym is not reported as unused. Those sections are
found by a word anywhere in their title, since each publisher words the heading its own
way: "CRediT authorship contribution statement", "Role of the funding source". A Word
paper often runs a statement on from a bold label instead, under one "Declarations"
heading or none: "**Authors' contributions** JMD, BC and CD designed the study". Such a
paragraph is the statement too, and so is the paragraph under a label that stands alone,
unless a heading stands there. The label's whole text has to name a statement, as a
statement's heading does (`STATEMENT_TITLE`), and be one of these: "**Contributions of
this study**" is the paper's own, and so is a label inside a paragraph.

**An author's initials in a bracket are a person.** A paper names who did what in its
Methods by the initials of its contributions statement: "by a single author (CD)", "coded
(JB and CD)" (the author's paper, 2026-11-10). Each word of two to four capitals in a
contributions statement, under a heading or, in Markdown, after a bold label that names one,
is an author's initials, and "J-MD" is taken whole and as "JMD", never as its parts. Where such
initials stand in a bracket, round or square, that holds nothing but them, joined by
commas, semicolons, "&" or "and", they are not reported, wherever in the paper. Anywhere
else they are read as any capitals are: an author whose initials are AE would otherwise
hide every undefined AE, the adverse events, so "AEs were frequent" is still reported
(Basile, 2026-11-10, choosing this over every use). A statement of acknowledgements, of
funding or of interests alone names no initials, since their capitals are institutions as
often as people, and JAMA's "Additional contributions", its acknowledgements, is one of
those; Known gaps says where one is read as a contributions statement.

**Where a Word paper's parts begin and end (Basile, 2026-11-27, after the loud
`abbreviation-used-before-defined` findings judged false on the corpus's Word papers).** These
are readings every gate that finds the part shares. A reference list's title in a block quote
opens the list under a line of `>` alone as under a blank line, which is how pandoc writes the
blank line between two quoted paragraphs of a Word document, "> **11. REFERENCES**:"; and
"Literature" alone titles a list, as a German paper has it, where the paragraph under it is
shaped like an entry (`text/reference_lists.py`; Basile, 2026-11-28, "Only over entry-shaped
lines"; over prose it is a section's title), so that G14, G4's word counts, the recycling
check and the gates that pass a list over read none of its entries. A heading set in bold
as a whole, "### **Abstract**", names the Abstract, and only whole, so "### **Abstract
reasoning tasks**" does not (`section_names.names_abstract`), for every reader of the
Abstract. An APA manuscript repeats
its title in bold to open its Introduction, with no heading: G14 ends the Abstract at a
paragraph wholly in bold, in it and after some of its text, that repeats a paragraph of four
words or more standing before it, the title as typed, inside the comment `init --from` sets
the title page aside in or not, or a title typed as a heading, its attributes aside, or held
in front matter as YAML reads it (decision D6; rounds 1 and 2 of #841), so the Introduction's definitions are the main text's; the
title in bold as the Abstract's first paragraph opens it and ends nothing. A paper's
Highlights, under "Highlights", "Research highlights", "Key points" or "Key messages", owe
no definition, as a keywords section does, a journal printing them beside the Abstract
(decision D4: the Abstract's definitions still do not serve the main text). And an indented
code block, lines indented four spaces or a tab after a blank line, not inside a list item,
its marker and how far its paragraphs are indented read as pandoc's fancy_lists reads them,
nor inside a footnote or a table, is
hidden as a fenced one is (`language._views`, which G15 and the code names
share), so R pasted into a Word paper's appendix is no prose.

**The title page is not read** (Basile, 2026-11-12, after the audit of his paper reported
"INSERM U1237", "UMR-S", "CHU de Caen Normandie", "PhIND" and "GIP Cyceron" as used and not
defined). Its departments, units and institutions need no defining, and nothing on it is a
definition: "Institut national de la santé et de la recherche médicale (INSERM)" in an
affiliation does not define the INSERM of the Methods. Its words make one use only, of an
entry of the list of abbreviations, which covers the title page's units and institutions
too: an entry only the title page uses is used (Basile, 2026-11-12, "Yes, count it"). A short
form the text defines and uses nowhere else but on the title page is unused, and its hint
says that the title page uses it and is not read for abbreviations (round 1 of #654).
Everything from
the end of the title page on is read as before. The other readings of G14, the spelling, the
terms and the notation, still read it.

Not every paper has an abstract, a letter to the editor has none, so the end is not found
by one word (`text/title_page.py`). The first file of the paper, and the first of the
supplement, is read from its opening, block by block, a heading or a paragraph, past the
front matter and a comment `init --from` set aside, and each block is one of five kinds:

- a line only a title page holds: an affiliation, a paragraph naming a department, a
  faculty, a university, an institute, a hospital, a school, a laboratory, a centre, a unit,
  a service, Inserm, CNRS or UMR, in English, French ("Département", "Service de"), German
  ("Abteilung"), Spanish ("Departamento") or Italian ("Dipartimento"), in pieces between its
  commas of ten words at most, the small words of names aside; an e-mail address; an ORCID
  iD; authors with a degree after a name ("Jane Doe, MD") or the mark of an affiliation
  ("MARTIN\\*^1^", "Doe1,2" as a PDF prints it); or a label, "Corresponding author",
  "Correspondence", "Running title", "Word count", "Keywords", "E-mail", "Affiliations", and
  in French "Correspondance", "Auteur correspondant", "Mots-clés";
- a line that may stand on one and says nothing either way: names with no mark, a date,
  "Received: ...", a note under a mark ("\\*These authors contributed equally");
- the paper's opening: a heading, a paragraph alone or a run-in label that names a section
  a paper opens on, the Abstract (or the journal's name for it), Summary, Introduction,
  Background, Methods and its variants, Results, Discussion, Conclusions, Main text, Letter,
  Highlights, Key points, Objectives and the like, an abstract's name in French, Spanish,
  Portuguese, German or Italian ("Résumé", "Resumen", "Zusammenfassung"), and a list of
  abbreviations, which a journal may ask for on the title page itself ("Abbreviations: Food
  and Drug Administration (FDA); ...", as Pediatrics has it) and which is read, its entries
  definitions as ever (round 1 of #654), where the glossary's opening pattern or its titles
  would open a list, "Abbreviations", "Acronyms", "Glossary", "List of abbreviations" or "List
  of acronyms", and the French "Abréviations" (rounds 2 and 3), past the title; or a letter's salutation, "Dear Editor,", "To the
  Editor:", "Sir,", "Dear Sir or Madam,", "Madame, Monsieur,";
- another heading: one of the back matter, "References", "Funding", or one that names no
  section, past the first block;
- prose: a paragraph with a word a sentence is made of and a title page is not, "we",
  "was", "is", "this", "a", "an" and the like, or "the" twice, or one sentence ending before
  another; or, with none of those, of eight words or more, three in five of them in small
  letters, the small words of names aside.

The title page runs from the opening to the first block of the last three kinds. It is the
title page where it holds a line only a title page holds, one where the paper's opening ends
it and two where anything else does, and 600 words at most, as `init --from` sets aside. The
first block is the title: a heading, or a paragraph of three lines and 40 words at most, one
sentence at most and no stop at its end, which may read as prose, and whose institution,
"Burnout among nurses of a university hospital", is no affiliation. A first paragraph of more
than three lines is read a line at a time, as a PDF's lines and a title page typed a line to
each stand in one paragraph, but only where none of its lines holds a sentence: an opening
paragraph of prose wrapped over lines is one block. So a paper that opens
on its Introduction has no title page, nor one whose title alone stands above it, nor one
whose opening prose names a university ("We taught pharmacology at the University of Rouen
(UR), France"): those are read whole. Where nothing marks a title page there is none; a
title page found where there is none would hide real findings in the paper's opening, so
each rule leans the other way. A LaTeX paper is not read so: the title page its class
writes, `\author`, `\affil`, `\address` and the rest of `FRONT_MATTER_COMMANDS`, is passed
over by its reader (above), and nothing here changes how a LaTeX paper is read.

**No definition is asked where none is due** (Basile, 2026-11-16, decision 28, after 35
findings the judges of the real-paper corpus marked false in 20 papers). A short form that
stands only in these places asks no definition and is not counted, in `audit` and in `check`
alike: the title page, all before the first heading or block the title page above reads as
the paper's opening, where that names the Abstract (a heading, "**Abstract**" in bold, a
run-in "Abstract: ..."), in the paper and in the supplement apart, a file with no heading
read for it as one with one (`_fronts`); a LaTeX paper's, before where its first abstract
runs, where no heading comes first. Where the opening names something else, or nothing
opens the paper, there is no title page, and the text before the first heading is read as
before (Basile, 2026-11-16, "No title page there"). A statement, under a
heading `STATEMENT_TITLE` names or `_QUIET` finds, run in from such a bold label, and in
LaTeX in an environment so named or after AASTeX's `\acknowledgments`; a keywords or Index
Terms line, and the list under a "Keywords" heading; and, in a PDF, a line its text repeats
word for word, its spaces made one and each run of digits read alike, among the first or the
last lines of half its pages or more and of three at least, never a line with a caption's
shape (`PdfText.repeated`; `reference_lists.is_no_entry`, round 3 of #699), which the
audit gives G14 by its lines. A
short form the text uses too is asked about as before, its uses in those places not
counted, and a use there before the text's definition is no use before it. A definition in
those places is still one, and a use there still keeps a definition from being unused: the
title page above, whose words are read for neither, is unchanged. Known gaps says where the
places end.

**What may stand undefined is data.** `data/abbreviations.yaml` holds a short list of what
general English reads as a word or a name, `DNA`, `UK`, `DOI`, and a few unit symbols with
two capitals together, `MHz`, `GPa`. It is short on purpose. A long list would decide for
every field at once what its readers know, and an entry with a second meaning hides that
meaning: `AD`, `BC` and `PM` were in the first version as eras and times of day, and the
first review took them out, because in clinical prose they are Alzheimer's disease, breast
cancer and particulate matter. To it are added the names
G2 already reads as names (`terms.yaml` and the project's `terms:`), the reporting
guidelines the toolkit has a recipe for, the ones the project declares, and whatever the
project lists under `language: known_abbreviations:` in `paper.yaml`. A listed abbreviation
that the manuscript defines anyway is still held to that definition.

**A few statistical abbreviations stand undefined, unless the journal asks.**
`data/statistical_abbreviations.yaml` holds ANOVA, RMSD, RMSE and SD (Basile's decision of
2026-10-23: a short list, from what journals let stand, and nothing the evidence leaves in
doubt). Its source is the one published style manual found that says so of statistics: the
ASA, CSSA and SSSA Publications Handbook and Style Manual, whose Table 4-1 of "widely used
statistical abbreviations and symbols" "do not require definition" in those journals
(chapter 4, read 2026-10-23). Of that table, SE, SEM, CV and LSD are left out, being status
epilepticus, scanning electron microscopy, cardiovascular and the drug in clinical prose.
CI, OR, RR, HR and IQR are not on the list: JAMA's instructions ask for every abbreviation
to be expanded at first mention, and the Cochrane Style Manual's list of abbreviations that
need no definition holds none of them, so a project whose journal lets them stand lists them
itself. The journal's profile turns the list off, `abbreviations: define_statistics: true`,
or names what is to be defined, `abbreviations: define: [CI]`, which is then reported where
it is undefined whatever exempts it, `paper.yaml`'s list included. Both are rules of the
page, quoted under `quotes.abbreviations.<key>` and held to it by G4.

**A glossary defines its entries.** Under a heading titled Abbreviations, List of
abbreviations, Glossary, Acronyms or List of acronyms, in any case, each line that gives a
short form and its long form is a definition where it stands: "ROR = reporting odds ratio",
"ROR: ...", "ROR – ...", as a list item or not, and the short form and the long
form side by side in a table's row or a definition list's item (in LaTeX, a `tabular` row or
a `description` item). A use above the glossary is used before its definition, as above any.
The glossary's lines are not uses, so an entry nothing else uses is unused. Journals often
ask for the list and for the expansion at first use as well, so a definition in the text that
gives the glossary's meaning again is not reported as given twice; a second one in the text
is, and one that gives another meaning is reported as two meanings.

The glossary's entries are said as such (the author's audit, 2026-11-11, of a list at the
end of a paper typed in Word: "MMOPK is used here, and defined later at ... Conclusions,
paragraph 26", and of an entry nothing used, "write 'Centre ... (Appears in author
affiliations)' out and drop the short form"). A use above an entry the text never spells out
is "used here and not spelt out; only the list of abbreviations defines it", with the hint to
spell it out where it first appears (where the text spells it out after the list, it is
defined later there, as any); an entry the text does not use, and does not define, is "in the
list of abbreviations and not used in the main text", with the hint to take it out of the
list unless a table, a figure, another entry or the supplement uses it; an entry the title
page uses is used (see "The title page is not read"). A long form is quoted as typed, where `repr` had doubled the backslash of an
escape, "d\\'Intérêt".

**A short form with a digit is asked about, not warned of.** A short form with a digit in it,
defined and not used again, is most often a name a paper gives once, the symbol of a gene or
of a protein beside it, "cannabinoid receptor 1 (CNR1)": of those judged in the real-paper
corpus, 15 were no fault and 6 were, "2D", "HIV-1" and "RQ1" among them, and nothing in the
form tells them apart. So it is a question (the author, 2026-11-29, "Report as a question"),
under the same code and key, and no correction writes it out; listing it among the paper's
`known_abbreviations`, or in an audit's `--known`, answers that it is a name. The audit counts
it with the questions and not with the findings, in its summary, its tiles and `--details`,
and `--editor` lists it as a kind of its own. A digit anywhere in the form
counts, and one in the long form alone does not. A form with none is warned of as before, a
symbol of letters alone among them, "AADAC", and so is an entry of a list of abbreviations
that nothing uses, its digit or not.

**A glossary may have no title.** A paper typed in Word often opens its list with a sentence
and no heading: "List of abbreviations and acronyms used in the text, tables, and figures.",
then letters' labels in bold, "**A--C**", and an item for each entry (the author's paper,
2026-11-10). Read as text, every item was a use of its short form, so each entry the text
did not define again was reported undefined. A paragraph that opens with "List of
abbreviations", "List of acronyms", "Abbreviations", "Acronyms" or "Glossary", in any case
and past the marks of bold or italics, opens a glossary where an entry follows it. The
glossary runs over the paragraphs that open with an entry and the labels of letters between
them, alone in their paragraph or as a heading, "### L". It ends with the last of them that
has an entry shaped like an abbreviation: "- **df**: degrees of freedom" is read where it
stands among the others, and "Note: the scores were ..." after the last entry is text. Any
other paragraph, and any other heading, ends it before it, so the text after a list is read
as text. A paragraph that names abbreviations without opening on the word, "We list the
abbreviations below.", opens none, and nor does one with no entry after it.

**A note's comma pairs define (Basile, 2026-12-16, "Label or run").** The note under a table
that a medical journal prints, "Abbreviations: CI, confidence interval; HR, hazard ratio.",
and the one with no label that a paper may print instead, "HCQ, hydroxychloroquine. ICU, intensive care
unit.", define each short form whose long form the words after its comma are, read as
after a sign (`_spelt_after`), one word as in a bracket after its short form (decision D8).
A pair defines after an "Abbreviations:" label, in bold or not, and in a run of two or more
with none, each opening its line or following a semicolon, a stop or a colon, and each ended by
a semicolon, a stop or its paragraph's end. A pair whose long form runs past its line's end, as
a PDF's note may wrap one, defines nothing, as a long form after a sign that runs on does, since
the words after the break may be the next sentence's, "ICU, intensive care unit" over "Data are
shown." (Basile, 2026-12-17, "Defines nothing"); the run is read on past it, but not into a line
that opens a new block. A lone pair in a sentence, "In ICU, treatment was long", is none. Such pairs are a
note's, as "ICC: intraclass correlation" is: they may give the text's meaning again, and the
paragraph they are in is its table's note (`gates.displays`). In the real-paper corpus a
labelled list of forty pairs was behind most of pdf-pharm-C1's 67 forms asked about as never
defined, and a figure's legend of pdf-biol-1 held an unlabelled run.

**A caption may restate a definition.** A legend has to be read alone. A definition in a
Markdown table's caption (`Table: ...`, or `: ...` beside a table), in a paragraph that opens
with the display it captions and a stop, a colon or a dash ("Figure 1. ...", "**Table 2.**
..."), or in a LaTeX `\caption`, is not reported as given twice where it gives the meaning
the text gave; another meaning is reported. A Markdown figure's caption, the text of its
image, is not read at all.

**A table or a figure stands alone (Basile, 2026-11-21, "Table stands alone").** "A caption,
legend or note defines for its own table or figure only: its definitions cover the uses in
that table, and are never compared with the text's." In the real-paper corpus about 104
judged false findings came from reading a display's text as the paper's: a legend restating a
form with a slightly different long form, a table's header defined in its own note below it.
A display's own text is found by its shape (`gates.displays`): in Markdown, a table's lines,
its caption (pandoc's, or a legend that opens with its number, above it or under it; APA's
number alone above the title, "Table 1." then its title), and each paragraph under it that
opens with a note's mark ("Note", "Abbreviations", a footnote's) or pairs a short form with
its long form ("ICC: intraclass correlation"); a legend with no table beside it, a figure's
or a supplementary table's, "**S1 Table.** ...", is a display with the notes under it; a
heading, and anything G14 does not read, ends one. In LaTeX it is a table's float whole, or a
`tabular` and its kin in none. In the text `audit` reads from a PDF no display is found,
and all of it is the text's (Known gaps). A definition there that gives a meaning the text
gives says nothing, so a display may define its forms again as the text does. One that gives
another meaning than every one the text gives is asked about (Basile, 2026-11-22, "Ask, don't
drop"): a question, `abbreviation-redefined` at INFO, never a warning, where that meaning is
first given in a display and once, naming the display's long form and the text's. A slip in a
note's long form, "Score" for "Scale", is then still before the author, and a display's own
wording costs no warning. Two displays are never compared with each other, so where the text
defines a form nowhere nothing is asked; within one display, its caption and its note giving
one form two meanings is still a warning, as in the text, and that definition is not asked
about besides, though its meaning is not the text's either (round 1 of #759). A use in a
display that the same
display defines is no use before the definition, wherever that stands in it, a header over
its note among them; and since a use there is a use, a definition used only in its display is
not unused. Everything else is read as before: a use in a display that does not define the
form is held to the text's definitions, and a form defined nowhere is asked about. Where the
text defines a form nowhere, a display's definition still counts for a use in the text, as
before (Basile, 2026-11-22, "Still counts"; `language._DISPLAYS_DEFINE_FOR_THE_TEXT`): a use
after it is defined, a use before it is used before it is defined. Covering its display alone
would have turned 18 true warnings of the corpus into questions or nothing, for 16 false
ones.

**Each other meaning is reported once.** A paper of the real-paper corpus gave one short form
another long form in each of six table notes, and G14 said so six times. A definition whose
meaning differs from the first is reported where that meaning is first given; a later one
with a meaning already reported is not reported again, and one with a meaning not yet
reported is (the corpus round of 2026-11-21). Whether a legend's other meaning is reported
at all is unchanged.

**What reads as a short form and is none.** Three readings that follow from how the text is
typed, and need no guess (the same round). Author-year citations typed after a long form in
its bracket, after its first semicolon, are no part of it: "QP2 (Quiet Profile 2;
Fictional, 2014)" spells out "Quiet Profile 2", each part after the semicolon ending on a
year the typed-citation reading reads as a citation's, as the short-form-first bracket
"(SDSS DR15; York et al., 2000)" was already read. A catalogue's designation, a form in
square brackets with a digit straight after the closing one, "[KX92]30", typed, escaped as
pandoc writes it from Word, `\[KX92\]30`, or in LaTeX's mathematics, `$[$KX92$]$30`, is
neither a definition nor a use. And a name whose parts underscores join, a series' or a
variable's, "QMP_RATE", `QMP\_DURA\_12mth`, is no use of a short form any of its parts is;
an underscore that joins no two parts, an emphasis mark's, joins nothing.

**A Word paper's own shapes and places (Basile, 2026-11-27, after the 62 loud
`abbreviation-used-before-defined` findings judged false on the corpus's Word papers).** Four
shapes of definition, each read through the same letters. A bracket of three pairs or more a
semicolon divides, each a long form then its short form in capitals, a comma between them or
none, "(strongly agree, SA; neutral answer, NA; strongly disagree, SDA)", defines each pair,
as "long form (SHORT)" would, a single capital, "agree A", being no short form; where an item is of another shape, or the bracket holds two, only its
last pair is read, as before, so "(OR, 1.2; HR, 0.8; RR, 1.1)" gives statistics. A colon pair
or an equals sign's whose long form cut at its first comma spells nothing is read on to the
next semicolon, stop, sign, bracket or line's end, by the same rules, "DASS: Depression,
Anxiety and Stress Scale;". A short form and its word before a semicolon after which the
bracket points to a display, "a low rank position (LR hierarchy; Figure 1, Panel B)", defines
as one before a typed citation does, the word before the semicolon holding a letter, and
its long form loses its last words while those before them still spell the short form, two
kept at the least, "low rank": the bracket's word is the long form's head, so the paper's
later "Low rank (LR) hierarchy" gives LR again and not another meaning (decision D10), and
"low rank role (LR group; Figure 1)" gives "low rank" too. And in the bracket after the short form one word is a long form where it is of letters
only, opens with the short form's first letter and is three letters longer at least, "HCQ
(Hydroxychloroquine,)" (decision D8); after a sign two words are still the least. A list of
abbreviations under its heading reads a line whose tab Word printed as a space, "DTL Dutch
Techcentre for Life Science (www.dtls.nl)", as an entry where the words after the short form,
up to a bracket, spell it whole, as they would in the short form's bracket, one word
among them, "HCQ Hydroxychloroquine" (decision D8; round 1 of #838). Two places owe no
definition, as a keywords line does, and a use there is still one: a paragraph wholly in bold
of 150 characters or fewer, which is how a heading is typed in Word with no heading's style
(decision D5); and a citation's author typed as text, its year after it, "(EOSC-HLEG,
2016)", or in a bracket on one line of author-year citations a comma divides, "(Kaye et al.
2009, NIH 2016a, NIH 2016b)", a part Word highlighted read as its words, "[Holdren
2012]{.mark}". **An organisation's citation** stands where a definition would, a bracket
that opens on a short form and gives a citation's year, "(AERA, 2024)", "(AERA, n.d.; Smith,
2010)" (`gates/organisations.py`; the author, 2026-11-29, "Organisation citations"). It is
read as any bracket is, with two differences. Where its words hold the form's letters and do
not name it, no letter of each opening a word and the words no proper name, "and/or data
files whenever feasible (AERA, 2024)", and the same text defines the form otherwise with
another meaning, it is reported as no second meaning, and is a use of the form to the finding
on one unused; it defines the form all the same, since an index's name may hold its letters
so, "the neuropsychiatric inventory (NPI, 1994)" (rounds 1 and 2 of #878). And a form that only citations define is not unused where each gives an author: an
organisation's proper name, "International Standards Organization (ISO, 2019)", or a surname
whose letters the words happen to hold, "(McLeod, 2024)". A licence's code alone in a bracket, "a Creative Commons Attribution
License (CC BY)", is not unused either where nothing else defines its form, and defines it as
before (`_LICENCE`; the author, 2026-11-30, "Build the safe form"). And a form of the statistical list, where the journal does not
ask it defined, is not used before a later definition that only a table's or a figure's own
text gives, "SD" over a table note's "standard deviation (SD)" (decision D2, narrowed on
2026-11-27, "Narrow it to displays": the statistical list only; a later definition in the
running text, tex-cs-lg-1's "root mean square error (RMSE)", is owed at first use, as DOI's,
on the shipped list, is). A display's definition still counts for
the text where the text gives none (decision D1, "Still counts", kept), and the letters still
decide (D9). Known gaps holds where each ends.

**A paper with no heading is read as one text.** A Markdown manuscript converted from Word
with its headings as bold lines has no section G14 can tell apart: the abstract is read with
the main text, so a definition the abstract and the Introduction both give would be reported
as given twice. Where the main text has no heading at all, G14 does not report
`abbreviation-redefined` in it, at any stage, and says so once, as a note, `no-headings`, at
the drafting stage only (Basile, 2026-10-23: "a note once, at drafting"). The headings are
added while the paper is drafted; once it is past that, the note would be said at every run
of a paper that keeps its bold lines. `check` gives G14 its stage, as it gives G3 and G12
theirs; called with none, G14 says nothing of it. A bold line in Markdown is not taken for a
heading. A Word paper with no paragraph in a heading style is another matter (Basile,
2026-11-09, after the web audit of such a paper gave mostly false warnings): there, a
paragraph whose words are a section's name alone, by the closed list a PDF's lines are read
by (`text.section_names.SECTION_NAMES`), is made a heading by `init --from` and read as one
by the audit, in bold or not (Basile, 2026-11-11), and the audit's report says how the
headings were read.

**Every finding is a warning, at every stage.** The reading of a definition is good and not
exact, and a name in capitals is not an abbreviation. The first plan for this gate had an
undefined abbreviation fail a submission build. Run on the realistic manuscript kept in
`tests/test_language.py` it gives 22 findings, of which two are names: a trial and a
statistics package. The first review's probes in chemistry and physics added formulas
and unit symbols to what it got wrong, and the rules for those are a reading too. A check that is wrong that often may advise; it may not stop a build.

**The short forms never defined are a question (Basile, 2026-11-16, decision 30: "Question,
both").** In the judges' sample of the real-paper corpus, 82% of G14's undefined short
forms were false: names (BOSS, 2MASS, STARLIGHT), designations (ISO-Oph31) and everyday
forms (TV, GDP), which no exact rule tells from a short form that needs its definition;
decisions 28 and 29 had taken out the cases that have one. `check` gave a warning for each
form, 1,004 over the corpus. G14 now asks one question for the paper
(`gates.language.Asked`, a `findings.Question`), at the first form's first use, in its
reading order (the abstract, the main text, the supplement): it lists every form with its
first use, asks "Do any of them need defining?", and names the answer, listing those the
readers know, in quotes, under `language: known_abbreviations` in paper.yaml and defining
the others,
which ends it form by form. It holds the warning G14 gave each form (`forms`), which
`--json` gives with `"question": true`. A question is a note, INFO: never a failure, never
counted as a warning, so it changes no exit code and no count at any stage (before, the
warnings warned at every stage and failed at none: no stage's behaviour changed but the
count of warnings). `Report.render` shows the questions apart, under "Questions for the
author", after the findings. The audit takes the question back to the warnings it holds
(`auditing.undefined.unasked`) and asks its own, in its words (`auditing.undefined`).
Used before defined, redefined and unused stay warnings.

The worked example found its own slip the first time the gate ran: the Introduction writes
"(ROR ...)" and nothing defines ROR. It is left as it is, because the example's review
records are tied to the text they read, so `check` on the example asks that one question (a
warning until decision 30).
`CI` is listed in the example's `paper.yaml` to show the setting.
