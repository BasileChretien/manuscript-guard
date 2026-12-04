# A rewording is held to the words

A language pass is trusted with the words: a co-author tidying a paragraph, an editing
service, a model asked to make the English read well. `check` cannot say whether it kept to
them, because `check` reads the manuscript as it is. An edit that writes
`{{results.ror.ci_low}}` where `{{results.ror.ci_high}}` stood leaves two bindings that
resolve. One that drops a citation leaves a sentence. One that retypes "90% CI" as "95% CI"
leaves a number the conventions know. Every gate passes all three.

`manuscript-guard reworded` compares the text with what it was and holds three things to
their places: every binding, every citation key and every typed number. It is a command and
no gate, because a gate has one text and this needs two. Basile chose its four terms on
2026-10-08.

**The text before is a commit's, or a copy.** By default each manuscript file is compared
with itself at the last commit, which is where an edit not yet committed is seen; `--since`
names another revision, and `--before` a copy of one file, for a text that is not in git. A
file that is new or gone since the commit is reported with the count of the facts that came
or went with it.

**Gone, new or changed fails; another order warns.** A fact that stood and does not, or
stands and did not, is either more than a rewording or a slip, and whoever reads the edit
should know which. The same facts in another order are a clause moved to the front of its
sentence, which is harmless, or two values that changed places, which is not. Nothing here
can tell those apart, so each place is shown and the command passes. G2 reports two bounds
that changed places where they were emitted as one interval; two counts in a sentence it
cannot know apart.

**A number is compared as typed.** "3" spelt out as "three", "1,200" closed up to "1200"
and "0.50" cut to "0.5" are each reported. The first two may be style and the third is not,
and a rule that guessed would have to read "one" as a number or as a pronoun. What an edit
does to the notation around a number is free: the space before a unit or a per cent sign,
the spaces around a sign of comparison, a hyphen made a true minus sign. So the edits that
tidy a manuscript's notation pass.

**A minus sign fails where it is sure, and is shown where it is not.** "-0.3" made "0.3" is
a number changed, and "1.2-3.4" made "1.2 to 3.4" is a range retyped. Which of the two a
dash is, is known by what stands before it, and only sometimes. After a space, an opening
bracket, a comma or a sign of comparison nothing stands that it could join: it is the
number's sign, and one that is gone or new fails. After a letter, a figure, a closing
bracket, a per cent sign or a bound value it joins, and is no sign. After a mark that can
open or close, an asterisk, an underscore, a dollar, a caret, a tilde, a quotation mark, it
is a sign where the mark opens and may be the dash of a range where it closes: "*-0.3*"
and "*n*-1", "10^-5^" and "10^3^-10^5^". And a mark that looks as if it closes may be a
product or a power, "x*-1".

Two reviews read that last case by rule and found the rule wrong each time. The first rule
took every such mark to open, and refused a range made "to" after one. The second took a
mark after a letter or a figure to close, and let the sign of "10**-6" go with nothing
said. It also read the sign of an exponent after "e", and so refused "Figures 1E-1G" made
"1E to 1G". Shown this, Basile chose on 2026-10-08 what the order already does: where it
is sure it fails, and where it is not the place is shown and the command passes. A mark
that can only open leaves the sign sure: one whose run stands at the start or after
something that does not join, or the first caret of its word. After any other, after a
figure and "e", and after a figure and one space or a line end, a dash that came or went
is a warning. A dash that stands as it stood and is read as a sure sign in one text and
as perhaps one in the other, "x*-1" made "x * -1", is no change.

The third review found what was concluded from this wrong where a number stands in
several places. All of it is from counts, and three things had to be counted apart. A
dash that may be a sign and stood before the edit is itself: counted among the dashes
now, the `*n*-1` of a later paragraph answered for a slope of -1 made 1, which only
warned. Only a dash that may be a sign and is new can be the sure one in another place.
The places count too: "fell by -0.3 and rose by 0.3" made "fell by 0.3 and rose by
-0.3" has the same figures and as many dashes, and with the sign no part of what is
compared nothing was said of it. Two signs that changed places and two clauses that did
look the same, so it is the order's case and a warning, `sign-moved`. And a number is
named with its sign only where the other text holds none of it.

The fourth review found the counts wrong the other way. Two edits of notation on the
same figures, `x*-1` spaced out to `x * -1` and "n-1" made `*n*-1`, each pass by
themselves, and together have the counts of a sign that came: one sure sign more, and
no fewer dashes that may be one. So where a number stands as often as it did, a sign
fails only if the counts say so and one of the number's places, taken in order, went
from a sure sign to no dash or from no dash to a sure sign. Beside the slope one does;
here none does, and the warning has it.

Two or three hyphens before a number are the dash pandoc prints for them, and are read
as one dash by what stands before the first: "1--3" is a range, and "-5 to -3" made
"-5--3" has lost the sign of the 3. A plus sign is part of the figures where a minus
would be a sure sign, and is not read elsewhere: "0.5, +0.3" made "0.5 +0.3" is told
as one number gone and one new.

A number with no nought keeps its point, ".05", and raised and lowered figures are
figures: the first review found "-.30" read as "30", and ten to the minus eight typed with
the characters made ten to the minus six with nothing said.

**A sign of comparison belongs to its number.** Until 2026-10-14 only the spaces around
one were spoken of, and the sign itself was free with them: "The association was
significant (P < 0.05)" made "(P > 0.05)" was reported as nothing to report, and the sign
says the opposite. Now `<`, `>`, `≤`, `≥` and `≠` before a number or a binding are read
with it, so "P < 0.05" is the fact `<0.05`, and a sign that is gone, new or turned round is
a fact gone and a fact new, which fails, as a changed number does. An `=` is read as what a
number standing alone says: "(OR = 1.52)" made "(OR 1.52)" is a copy-edit and passes, and
"P = 0.04" made "P < 0.04" fails. The spaces around the sign are still free, a space of any
width and one line break, and so is how it is typed:
"<=", "≤" and "⩽" are one sign, and so are the full-width forms and the escape `\<`
that Word's round trip writes. A ">" is no sign where it is the head of an arrow, "5 ->
10", escaped as pandoc writes one, `5 -\> 10`, or in full width; where it ends an HTML tag,
"<sup>2"; or where it marks a block quotation: at the start of its line, after a blank
line, a quoted line or nothing. A ">" that starts a line in the middle of a paragraph is the sign of a sentence
wrapped there, since pandoc opens no quotation without a blank line before it. The sign
before a binding is held as well, because "P < {{results.p}}" made "P > {{results.p}}"
turns the result round as surely as a typed one. "≈" and "~" are not signs of a
comparison and are left as they were.

**It is read once, with a count.** Whether a fact is gone or new is known from how often it
stands in each text. Where the order changed is known from a count of what one text has had
that the other has not: each stretch ends where the count is settled, so two clauses moved
in two sentences are two warnings. Lining the texts up fact by fact, as `difflib` does,
takes the square of a manuscript's length on a text where one number stands on every line.

The readings of a binding and of a citation are the gates' own: `placeholders.PLACEHOLDER`
with what pandoc drops blanked, and `find_citations`. A test holds the bindings to the ones
`placeholders.parse` calls well formed, which this does not call. When this was written
`parse` counted each binding's line from the top of the file, and a comparison of two long
texts showed it; #213 has since put that right.
