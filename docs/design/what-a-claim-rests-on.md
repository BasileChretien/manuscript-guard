# What a claim rests on

A statement about the toolkit rests on one of four kinds of evidence, and says which; a
choice or a judgement is neither, and says so:

1. **A deterministic test is green in CI.** Most of what this document says of a gate rests
   on this: its corruption cases, the generated inputs and their broken rules, the
   differential readings. It proves the gate does what the test holds on the inputs the
   test has, and no more.
2. **A measurement on real inputs**, with its date, the inputs, and what it found, negative
   results included. Some are recorded where they belong (`audit` on a submitted paper; a
   clone of the project whose input digests failed). Two would measure the toolkit as a
   whole. The review panel read against defects already known has been run once, on the
   example's own manuscript and not on a real paper ("What the panel finds of the defects
   we know"). How often G6 fires on clean text written by people has been measured once,
   on 384 biomedical research articles of 2010 to 2022, and its rate thresholds set from it
   ("The AI-writing lint measures rate, not presence"); no text written by a model was read.
3. **The author used it on a real manuscript.**
4. **Someone else did.**

Tested, committed, reviewed, merged and released are different statements as well. A review
of a pull request is no test; a release on PyPI is no use.

The test of the whole toolkit is a measurement, not a claim: on real projects, are critical
problems found before submission, by the tool or by the person it sends the author to? It
has not been measured. The two above would be first steps, and real users the
next.

**Defaults taken, not decided by the author.** Where the author was asked to choose and did
not, and a default was taken, it is recorded here with its date, in those words, so that a
default is never read as a decision. None has been taken. Two choices put to the author are
open: the model for the paid evaluation runs, which wait unrun, and which gates and
commands have run on the author's real manuscript, for the README's "Status".
