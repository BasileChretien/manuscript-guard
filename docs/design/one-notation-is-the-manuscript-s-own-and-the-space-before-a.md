# One notation is the manuscript's own, and the space before a unit is the SI's

"P = 0.03" in the Methods, "p=0.04" in the Results and "*P* <0.001" under a table are one
statistic written three ways. Which way is right is a journal's to say: one house prints a
capital italic *P* and another a lower-case p, one joins the bounds of an interval with
"to" and another with an en dash. That the manuscript writes each thing one way is a fact
about the manuscript, the same in any field. It is the distinction the abbreviations
started from, and G14's fourth reading applies it to four things:

| Code | What is held to one form |
|---|---|
| `notation-p-symbol` | the symbol of a P value: "P", "p", "*P*", "*p*" |
| `notation-sign-spacing` | the spaces around the sign after `P` or `n`: "P = 0.03" or "P=0.03" |
| `notation-interval` | what joins the two bounds of an interval: "to", an en dash, a hyphen, a comma |
| `notation-percent` | "5%" or "5 %" |

**The manuscript's convention is the form it uses most.** Each other form is reported
once, where it first stands, with both counts: "the P value is written 'p' 3 times; the
manuscript writes 'P' 12 times". Where two forms are used as often, the later one is the
one shown, and the finding says they are level. A count cannot say which form the journal
prints, and the hint says so: the instructions decide, and where they are silent the
majority is as good a convention as any. A space on one side of a sign only, "P= 0.03",
is no convention anywhere and is reported whatever the rest of the manuscript does.

**A value is a value, typed or bound.** In a manuscript of this toolkit the numbers are
bindings, so "(95% CI {{results.ror.ci_low}} to {{results.ror.ci_high}})" has no digit
in it after "95". The reading takes each binding that stands in a sentence for a number,
and reads the notation around it. A binding with something hidden on both sides of it
stands in a listing, a comment or an equation, and is no number of the prose.

**Only what is typed is read.** How a bound value is printed, its decimals, its leading
zero and its thousands separator, is the emitter's doing and a journal's rule, and
consistency says little there: an odds ratio and a P value are rightly printed to
different precisions. Basile left that out of this reading on 2026-10-08.

**Only where the reading is sure.** The sign is read after `P` and after `n` and nowhere
else: "aged <65 years" is written closed in papers that space "P < 0.05", because there
the sign is a modifier and not a comparison between two things. An interval is one that
"CI", "CrI" or the words "confidence interval" introduce. Known gaps lists what that
leaves unread.

**What a house style does on purpose is not a second form.** The first review of this
reading found four things it had counted against a manuscript that was right. A house
that joins the bounds of an interval with a hyphen, as JAMA does, writes "to" where a
bound is negative, so that the dash is not read as its sign: an interval joined by "to"
with a typed negative bound says nothing of the rest and is not counted. A `P` with a
typed value above 1 is a pressure, a partition coefficient or a number of predictors,
and no P value, unless a power of ten follows its figures or it is ten itself to a
negative power, "P = 3.2 x 10-9", "P < 10^-5^". The figures are read and never made a
number:
the first fix converted them, and Python refuses more than 4,300 digits, so a line of
sevens after `P =` made the gate raise. A capital `P` that opens a sentence has its
capital from the sentence,
in "P < 0.05 was considered significant" as in "P values were two-sided"; the spacing
of its sign is still read. And a level of confidence stated after the letters, "a
confidence interval of 95%, 5% margin of error", is no bound. Nor is a first bound a
level: in "(95% CI 80%-93%; 12 studies)" the 80% was taken for one, "-93" for a bound
and the semicolon for the join, until the third review. A level has no bound in percent
after a hyphen or a minus sign against its percent sign.

**The space before a unit is not a matter of counting.** `notation-unit` reports a number
that runs into its unit, "5mg", "10mL", "37°C", wherever it stands, in a manuscript that
always writes it so too. Here a field-neutral authority speaks: the SI Brochure (9th
edition, section 5.4.3) sets a space between a numerical value and its unit symbol, with
the one exception of the degree, minute and second of plane angle. One finding carries the
count and the first few examples, since the remedy is one habit and not a list of places.
The Brochure asks for the same space before "%" (section 5.4.7), and there most medical
journals do otherwise, so "%" is held to consistency alone. Basile chose both on
2026-10-08.

**A space left out around a number is not a matter of counting either.**
`notation-space-missing` reports a number typed against the word after it, "0.41points",
"10hours", an ordinal's included, "2ndyear", and a word typed against a signed number,
"to+0.77": no house style writes these, and the author's Abstract had eight of them
(2026-11-10). The word is three lower-case letters or more, so a unit closed up stays
`notation-unit`'s, and one of the lower-case units of three letters or more, "30min", is
left to it; its plural, "5mins", which `notation-unit` does not read, is a space left out
(round 1 of #613). A stop ends the number after a word, "to+0.77.", and a bound value is
read there too. A number that stands inside a name, "p53mutant", "COVID19cases", is known
by the letter before it; a number in hexadecimal, "0xff", is left alone. Nor is a number
read inside a piece raised or lowered as pandoc writes one, `~…~` or `^…^`, where a Word
table's note converted to Markdown writes a symbol's index, "u~0school~"; nor anywhere in a
run of characters with no blank in it that holds a word joined by underscores, a name from
code as `code-name-in-prose` reads one (`code_names.joined_names`), so the two readings
agree on what a name is. The run is taken as `code-name-in-prose` takes it to look for a
path (`code_names.joined_runs`), so `UNEMP\_DURA\_6-12mth` in a LaTeX data table, whose
name ends at the hyphen, is no "12mth" typed against its number; nor is a unit closed up in
such a run, `DOSE\_6-5mg`, nor a word against a signed number, `RATE\_x-to+0.5` (Basile,
2026-11-22, "Skip the whole token"). An "=" ends the run, so the value after it is read
unless it runs on into the run of another name: "C_max=12mg" is a unit closed up, and
"(t_1/2=5h)" reports "5h" ("'=' ends the token"); a hyphen ends nothing, nor does any other
sign (Known gaps). `code-name-in-prose` looks for a path in the run as before, past
an "=" too. In text the audit read from a PDF a word typed against a signed number is
not read at all: pdftotext sets a superscript or a subscript on the line, so "cm−3",
"yr−1", "cos−1" and "tn+1" are exponents and indices there, and on the real-paper corpus
every such finding was one (Basile, 2026-11-21, "Skip in PDF text"). The audit says which
staged file came from a PDF (`check_language`'s `pdf`). The audit's
Abstract against Results reads the numbers of such words, and of pieces closed up by a
round bracket, a colon or a semicolon, "CI):+0.05", "45%(95%CI:40-50%)" (below).

**A unit is known by name, and the short names are few.** The symbols read are listed in
`gates/notation.py`. Of those of one letter only `g` and `h` are among them: "5m" is as
often five months, "1L" a first line of treatment, "30s" an age and "3A" a grade. And
those two are not read where a number and a letter are a name: in a sentence that has
named a figure, a table or a scheme before them, where "3g" is a panel; standing
against the word for a compound, a product or a derivative, alone or in a list of its
kind, "compounds 3g and 4h"; or alone between marks of emphasis, where "**3g**" is the
seventh of a series. Those words are ordinary prose too, and the second review found
"each compound was incubated for 24h" passed over, so a name has to stand against its
word. Nor is `g` read as a gram where it is a force: after a number of five figures or
more before its decimal point, or after a word of centrifuging in its sentence.
"12,000g" is printed closed, and "12,000 g" would be twelve kilograms. Four figures
was the rule for a day and took a birth weight, "2500g", for a force. Shown both,
Basile chose five on 2026-10-08: the word of centrifuging is nearly always there, and a
birth weight never has one.

**It is read where the manuscript speaks**, as the vocabulary is, the contributions and
acknowledgements included: a P value there is the author's. Not in a quotation set as a
block, the reference list, or anything the masking hides.

**Every finding is a warning**, at every stage. A `p` can be a proportion, and a majority
is not a rule.

The example joins the bounds of its five intervals with "to", sets "%" against its number
and states no P value with a sign, so it has nothing to report.

**What has one answer is offered as an edit, at every place** (`notation_edits`,
`spelling_edits`, `abbreviation_edits`, gathered for a project by `language_edits`;
`corrections.py`). The author asked for a copy of an audited paper with
the corrections in Word's Track Changes (2026-11-11), and chose the kinds: spelling,
spacing, intervals and abbreviations. A finding names the first place only. An edit is one
change at one place, and the readings make one at every place: each sign after P or n
spaced as the manuscript spaces most of them, each interval joined and each "%" set as
most are, a space between a number and the unit or word it runs into, each word of the
other English respelt in the paper's, with its capital, and each abbreviation defined and
not used again written out where it is defined: "the reporting odds ratio (ROR)" loses its
bracket, round or square, and "ROR (reporting odds ratio)" becomes its long form, with the
capital of a sentence it opens where its first word is in lower case. Only where the
bracket holds the one form and nothing more, and never an entry of a list of abbreviations,
which the list is to drop, nor a definition among the acknowledgements, which nothing is
expected to use, nor one after "a" or "an", chosen for how the short form is said ("an
SAE"), across spaces, line breaks, LaTeX ties and the marks of emphasis and quotation
`*_"'` and curly quotes, nor a square bracket pandoc prints that runs on into braces
that are no attributes or a label nothing defines ("[HR]{see below}", "[HR][none]"), nor
the main text's where the supplementary material uses the
form and does not define it, so leans on it, which is then not reported as unused either
(rounds 1 to 3 of #645). A link's text defines nothing (Basile, 2026-11-28, "A link
defines nothing"), so no edit meets one, a shortcut reference `[ROR]` among them, whose
brackets an edit took out before; nor does a span's ("Span defines nothing", the same
day), "[HR]{.smallcaps}", and a definition inside a span is written out inside it,
"[the hazard ratio (HR)]{.mark}" becoming "[the hazard ratio]{.mark}". A round bracket is
no link's: in "the
number needed to treat (NNT)[@smith2020]" the bracket goes and the citation stays.
Where the readings
are not sure there is no edit, and the finding stays for the author: two forms used as
often; the
P's symbol, which is the journal's; a dash beside a negative bound, which would read as its
sign; two or three hyphens against an interval's high bound after a negative or bound low
one, "-1.2--0.3", which may be pandoc's dash or a hyphen and the bound's minus sign (after
a positive one, "1.2--3.4", they are the dash); a word the list spells two ways; a word
inside a quotation set inline, in double marks or single ones, somebody else's or a
title's (Known gaps says where a mark misleads it); a paper mostly in the
other English than it declares, whose declaration is likelier wrong; one that declares
none and has as many words of each; and the two endings of `spelling-mixed`, where the
list does not pair every word. A join is written as the kept form is typed, set evenly:
a hyphen typed with a space on one side is not copied. The edits of one stretch, or of
stretches that overlap, are one correction, and two that touch the same characters
differently are both dropped: an insertion at either end of another's change touches it.
An edit's place is the passage's text, which for a .docx is the text pandoc converts it
to. Held by
`tests/test_properties.py`, which builds each manuscript with the text its edits must
leave, and by `tests/test_corrections.py`.
