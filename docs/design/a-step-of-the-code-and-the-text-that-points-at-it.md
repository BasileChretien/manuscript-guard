# A step of the code and the text that points at it

The ledger of G9 records that a person read the Methods against the analysis, file by file.
A file is a coarse thing to have read. A comment edited in it asks for the whole Methods to be
read again, and the report cannot say which paragraph describes the code that changed.

So the reading can be kept pair by pair. The analysis marks a step of its code, in either
language:

```python
with em.step("ci"):                          # R: em$step("ci", { ... })
    se = math.sqrt(1 / a + 1 / b + 1 / c + 1 / d)
    low = math.exp(math.log(ror) - z * se)
```

The Methods end the text that describes it with `{{method.ci}}`, an anchor that prints nothing,
in the document or the annotated copy, from `render`, or to a review panel. Its line stays,
so a line that holds nothing but anchors and spaces prints as an empty line, and an empty line
ends a paragraph. Inside a paragraph, with one sentence to a line and an anchor on the line
under its sentence, the document then breaks the paragraph in two where the source has one.
`check` warns of each such line (`method-anchor-line`): one with a line of the paragraph above
it and, below it, a line that is neither blank nor another such line. Lines of anchors one
under the other are one run, warned of once at its first line, where the paragraph ends; so
anchors one to a line at the end of a paragraph, above a blank line, are not warned of. As
first written the rule looked only at the line directly below, and warned of `{{method.a}}`
over `{{method.b}}` at the end of a paragraph, which ends nothing. The line was printed as no line for a while, and that turned a list
or a table written directly under the anchors into running text, with nothing reported. What
stands under the line cannot say whether the author meant a new block or the same paragraph,
so the printing is left as it was and the author is told. A property holds that the lines
warned of are exactly those after which pandoc reads a new paragraph that the source does not
have.

**What an anchor claims.** The text before it, back to the anchor before it or the start of
its paragraph. A blank line or a heading starts a paragraph, and a comment on a line of its own
does not. Anchors side by side claim the same text, for a sentence that describes two steps.
An anchor on a heading's own line is in no paragraph, so it claims nothing and nothing judges
it (Known gaps).
The extent is where the author put the anchors. A rule that found the sentence an anchor ends
would have to know where sentences end, after "e.g." and "et al." and a number, and a pandoc
span around the claim would make every Methods paragraph harder to read in the source. An
anchor that opens its paragraph claims nothing and fails.

**What a step records.** The lines of its block and a digest of its code read as code: the
Python AST without positions, docstrings or the type of each string, and R's `deparse`, so a
comment, a blank line or a re-wrapped call changes nothing. Functions the step calls that the
analysis defined itself are followed, through the functions they call, and are part of the
digest; a package's function is not. A step that never runs, in a branch the run did not take,
is not recorded. The Python digest is not `ast.dump`, which writes the same tree differently
from one Python to the next.

**What the lock records.** Each step and the claim pointing at it, as a pair: the step's name,
the claim as written with its spaces read as one, the digest of the code, and the day it was
read. `methods --reconcile` records every pair and every file; `methods --reconcile ci` only
the pairs of `ci`, leaving the files and the other pairs as they were, since nobody read those.

Either may come first. A lock that records a pair is a lock for the pairs, whether or not it
records a file, wherever the analysis folder holds a file G9 reads: after
`methods --reconcile ci` in a project nobody has reconciled, the pair of `ci` is held to its
code and its text, every other pair is one never read, and `methods-never-reconciled` goes
on saying, once, that the files were never read against the Methods. Where the analysis
folder holds none, as with steps marked in scripts outside `analysis/`, `check` holds no
pair to the lock and says nothing of a step that changed, while `methods --explain` reports
each pair as it stands whenever the lock records one. A lock of pairs alone written now has
no `reconciled_on`, which is the day the files were read; each pair has its own `read_on`.
One written by 0.2.436 keeps the day it recorded, and a later `methods --reconcile <step>`
keeps it too. No gate reads that day. As first released, a lock counted only once it
recorded the files, so the step read first could change with nothing reported but that
warning.

**What is checked.**

- An anchor in a paragraph that names no step the run recorded fails, at every stage. A
  sensitivity analysis described in the Methods and left in a branch no run takes is found
  this way.
- From `internal-review`, a pair fails when its step's code changed since it was read, when its
  text changed (the finding says what it was), or when it was never read. A second text
  pointing at a step is a pair never read, not the first one changed.
- A step no text points at is a warning.
- A line of nothing but anchors inside a paragraph is a warning at every stage,
  `method-anchor-line`: the document ends the paragraph there.
- A Methods paragraph that points at no step, in the main text's Methods or the
  supplement's, is counted, and listed by `manuscript-guard methods --explain`, not reported
  as a finding. A paragraph on ethics
  approval or on the data source has no step to point at, and a warning nobody can clear is
  one that gets ignored.

`methods --explain` prints every claim with the lines of the step that backs it and how the
pair stands, then the open paragraphs, then the steps nothing describes. That is what a person
reads to check the Methods against the code. Whether the text describes the code correctly is
still theirs to say: an anchor shows that someone pointed a sentence at some code. `checker
build` puts the same claims and open paragraphs to the co-authors, each beside its code
("The Methods against the code").

**In Word.** An anchor prints nothing, so a co-author never sees it. The round trip does not
place it by Word's words. Anchors that end their paragraph are set aside before the paragraph
is aligned and put back after it, so a rewording in Word comes back with them. An edit to a
paragraph with an anchor anywhere else is refused, with the reason, since Word's text cannot
say where the anchor goes in the new wording.

**In the example**, reading each pair turned up the ambiguity a review round had already named:
the signal criterion spoke of "a lower bound of the confidence interval" where the analysis
computes two intervals and uses the 95% one. The text now says which.
