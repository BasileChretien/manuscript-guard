# Generated inputs belong to the suite

Between 24 September and 6 October 2026, 192 of the 516 independent-review verdicts posted
on this repository's pull requests described a campaign of generated inputs that the
reviewer built for that one round: 124,000 vocabularies and manuscripts for a pull request
of 485 changed lines to G14's vocabulary, sixteen million lines of Markdown signs for the
rule that reads TeX in a title, a million quotations for six entries of a folding table. Each generator was
written from scratch, run once, and went with its scratch folder. They found real defects,
and the next round started over.

Since 2026-10-07 a review reads the diff and may run the project's own tests, and builds no
campaign of its own. Where a change needs one, the finding is that the suite lacks it. So
the campaigns are in the suite, on Hypothesis:

- `tests/generated.py` holds the generators: manuscripts, and the bare signs and the
  bindings they are drawn among, vocabularies, one-line titles, sources and quotations of
  them, the settings typed into a project, a co-author's sessions in Word, and the inputs
  each reading is asked about (`INPUTS`). `tests/test_properties.py` holds more, each
  planting what one property looks for among drawn words, such as cited clauses, typed
  parameters or the spellings of the other English.
- `tests/readings.py` names each way the package reads a text, at the widest door it has
  (`READINGS`): `mask`, the text G14 reads, G2's reading of every number, `check --json` on
  a new project, and the round trip of a paper typed into a new project, built, edited in
  Word and imported, among them.
- `tests/test_properties.py` holds what a reading owes its input, and
  `tests/test_generated_sessions.py` what an import owes the source.
- `tests/test_differential.py` puts each input through the base branch's source and
  through the working tree's.

## What is held

The reviews checked the same few things of every change, by hand. They are tests now:

- **Nothing raises, and the answer is the same the second time.** A gate that raises is
  reported as `gate-errored` and reads nothing. A reading that keeps something between two
  texts answers for the last one.
- **What is hidden leaves every other character in its place.** A finding's line is
  counted in the text a gate reads and shown in the file the author opens; they agree only
  while hiding changes no length and moves no line break.
- **Every match maps back.** A span lies in the text and no two of a kind overlap. An atom
  is the text at its offsets, on the line and column it gives, and holds nothing hidden.
  Every digit a reader sees is in an atom, the exponent on a unit apart. A verdict is the
  same with the file's scan and without.
- **What is planted is found, there, and nowhere else.** A term the paper gave up is
  planted among words that are nobody's, in every way the rule says it is found, and the
  finding has to give the count and the line of the first. The same term is planted in a
  quotation, a listing, a comment, code, a link's address, an image's caption and the
  reference list, and must not be counted. The spelling reading is held the same way, with
  a name, an identifier, a file's name and an address as what it must leave alone. These
  are the tests that fail when a rule stops finding anything.
- **The order of a list changes nothing that is found.**
- **A quotation typed from its source is found in it**, with the keyboard's characters
  for the typographer's, and one with a word the source lacks is not. A value is stated
  whole or not at all.
- **What the TeX rule reports stands in the line**, and the sentence and the rule agree on
  whether there is anything to say.
- **`check` writes nothing**, no gate fails to run, and settings that cannot be read end
  in one sentence.
- **What an import writes is what the co-author typed, where they typed it.** The reviews
  found the wrong writes on papers "built from four sentences, so that paragraphs,
  headings, captions, list items, quotations, line blocks and divs read alike", with a
  paragraph deleted in front of a block that reads like it. So a session is drawn on such
  a paper: three to seven blocks of eight kinds, each one of a few sentences with a word
  of its own, by which it is known again. The co-author rewords or deletes one to four of
  them, as Word deletes a paragraph and leaves its bookmark behind, or with the bookmark;
  in some sessions the author has since reworded a block in the source, removed one or
  added one, and the import is forced. Afterwards every block of the source is the
  block as it was, or the block with the co-author's own rewording of that block. Whether
  a rewording lands or is held back is the import's to decide and is not asserted: a
  document only saved, and one word changed in one paragraph, are written out beside the
  property, and what used to land is the comparison's to say, below.

A property that passes on a broken rule holds nothing, and whether it does is decided by
the generators. So each rule a property holds is broken in place, one at a time, and the
property that is there for it has to fail. `BROKEN` in `tests/test_properties.py` names each
broken rule, in a sentence that says what is broken, beside the property that has to catch
it, and `BROKEN` in `tests/test_generated_sessions.py` the ways the import is broken, below;
`CHANGED` in `tests/test_differential.py` names the lines the comparison changes. The
lists are kept there and not here: kept by hand in this file, every pull request that added
a case changed the same lines, and each merge put the next one in conflict.
The import is broken three times the same way: a rewording written over the next
paragraph, one written a second time, and one written over the next paragraph only where
an identified paragraph did not come back at all. Each is known by the sentence that
wrong write produces, since an import that merely raised failed the property too and was
taken for one. The first two are shown by the first session Hypothesis plays, which is
always the simplest: three paragraphs, the first reworded. So they hold nothing of the
eleven that are drawn, and the first review of this work said so. The third passes that
session and has to be caught by a drawn one.

What the sessions are is held twice, each thing under the name a failure gives it.

- **Of the generator**, on two thousand sessions that are drawn and not built: every
  kind of block; a paragraph reworded, deleted with its bookmark, and deleted as Word
  deletes it with the bookmark left on the block after; that bookmark left on a reworded
  block with no identifier of its own, which is the shape of #121's case, and on a
  reworded paragraph, which then carries two; a block with no identifier reworded and
  deleted; and each thing an author does to the source meanwhile. Under each of thirty
  seeds the rarest of these, the shape of #121's case, was drawn twelve times or more; in
  six hundred sessions, under one seed of thirty, once.
- **Of the twelve the import is played on**: the case of #121, by what the import said. A
  session of that shape, and of the block the bookmark was left on, quoted, the sentence
  #121 made the import say: that nothing in the document tells the paragraph reworded
  from the text that stood under it. And the import having written in three sessions or
  more, beside a deletion, beside a paragraph that went with its bookmark, and when it
  was forced.

The third review of #190 found the two bookmarks counted as one thing under #121's name,
and the twelve of the day with the join only. The review after found the shape taken for
the case. The import reads a join where a second paragraph deleted the same way stood in
front, since both bookmarks are passed on; it can tell which is which where the block is
a heading; and it refuses for another reason where the source changed there since the
build. Of six seeds listed as having everything, two passed without the import once
saying #121's sentence of a deleted paragraph. So the generator is asked for the shape,
which is all a draw has, and the twelve for the sentence.

The second review found the first form of this asking for the word "deleted". The twelve
of the day had it three times and never as the document it stands for: a caption has no
bookmark to leave, and the last paragraph has nowhere to leave one. So a deletion is
counted only where an identified paragraph is deleted and the block after it stays. That
form was also tested with twelve copies of the simplest session and any failure at all,
which reached its first line; now each thing asked is seen lacking, by its name, on
sessions written for that.

The twelve are drawn from a seed written in the test, and every other generated test from
its own source. Seeded from its source the property drew twelve other sessions when one
word of its docstring changed, and of forty seeds three drew twelve that had what was
then asked: the second review changed the word and showed it. Drawn from the seed, the
twelve change with `sessions()` and what it draws from, with the pin of Hypothesis and
with the seed, and not with the property's text. The test that holds them fails with a
message that says so and lists the numbers worth pinning in its place, and both ways it
can fail are run by a test: a bare assertion once stood in front of that message and
failed first. Under a seed the run
names, or more examples, the twelve are others. The property is held of those too, and
the two tests that are about the pinned twelve are skipped, with the reason.

The sessions are weighted towards rewordings, and touch at least one block, because the
first way the import was broken, a rewording written over the first paragraph of the
file, passed all twelve as they were first drawn.

## Drawn from a pool, not from a grammar

A manuscript is drawn piece by piece from one pool: words, what ends a sentence, numbers,
citations, bindings, code, what opens a block and what closes one, whole blocks, and the
bare signs of Markdown. Nothing pairs an opener with its closer. A grammar of Markdown
writes only what its author knew to be a block; the pool writes a heading under a
paragraph's last line and a comment nobody closed, which is where the readings have gone
wrong. It is also one draw for each piece where a grammar took several, and Hypothesis
spends its time on draws: the first generator here was a grammar, and a manuscript took
about four times as long to draw as one from the pool does.

Two things about Hypothesis were measured and are built round:

- A list drawn in one go is five long on average, however long it is allowed to be. Five
  pieces are a sentence, and nothing in it is far enough from anything else for two rules
  to meet. A short list and a long one are both drawn, the long one twice as often.
- A choice between two strategies is not made in the proportions asked for. Asked for two
  manuscripts to one run of bare signs, it drew 68% signs. So the signs are in the pool,
  and a property that wants both kinds of text takes one of each.

## The same inputs every time, and a limit

A generated test in CI has to fail for the commit that broke it and no other.

- **Derandomized.** Hypothesis seeds each test from the test's own source, so a commit that
  changed nothing draws what the last one drew. That alone was not enough: it also takes
  about one value in twenty from the constants it reads out of whatever local modules are
  imported, so the same test drew different inputs alone and after the rest of the suite
  (two different sets, measured). The pool of constants is emptied, which replaces one
  internal of Hypothesis, so the version is pinned to the day as ruff's is, and a test
  draws the same sixty inputs in two fresh processes, one of which imported the whole
  command line first. A test seeded from its source draws other inputs when a word of it
  changes. Where a test draws few and is also held to what they are, that is a failure
  nobody caused, so such a test names a seed and is drawn from it (`pinned`): the twelve
  sessions are the one case.
- **Bounded by a count, not by a clock.** Each test says how many inputs it draws. No
  input has a deadline: a time limit on one example fails a healthy rule on a busy
  machine, as `check_linear` exists to say.
- **A hard limit on the whole test.** A generated input is one nobody chose, and now and
  then it is the one a pattern backtracks on for ever. A timer thread cannot interrupt
  that: the matching is done in C with the interpreter held. `faulthandler` watches from a
  thread of its own, prints where every thread stands and ends the run after fifteen
  minutes, to the terminal's own standard error, taken before pytest captures it.
- **More when somebody wants more.** `MANUSCRIPT_GUARD_MORE_EXAMPLES=50` draws fifty times
  as many, and `MANUSCRIPT_GUARD_SEED=7` draws them from another seed. That is the
  campaign a reviewer wrote a script for: the suite's own generators, run longer.

## Old against new

`tests/test_differential.py` reads each generated input with the base branch's source and
with the working tree's, and a difference fails, cut down to the smallest input that shows
it.

- **Two processes.** The package imports itself by its full name in all 444 places, so a
  second copy loaded beside the first would use the first's modules wherever it imported
  one, and the comparison would be of a thing with itself. Each side is a process with one
  source on its path, which says in its first line where it found the package. A reader
  that found another is refused: with nothing at the path it is given, Python falls back
  to whatever copy is installed.
- **The base is exported.** `git archive` writes the base commit's `src/manuscript_guard`
  to a temporary folder. No worktree is registered and no ref is made, so a run that is
  killed leaves nothing in a repository several sessions share.
- **Which commit.** `MANUSCRIPT_GUARD_BASE` names it. For a pull request GitHub checks out
  a merge of it into the base branch as that branch stands, and CI's `old-against-new` job
  names that merge's first parent, so the two sides differ by the change and by nothing
  main took in since. It first named `pull_request.base.sha`, which GitHub stores with the
  pull request and does not move when the base branch does: once main had merged anything,
  the job compared an older main with the merge, everything merged since counted as the
  pull request's change, and an entry another pull request had declared and merged
  excused its reading here too. The first review of this work found it in the repository's
  own record, where #83's stored base was four commits of main behind the merge its last
  run checked out. Named and not found, the run fails, and so does a name that is set and
  empty. Unset, it is where the branch left `origin/main`. Where that cannot be told,
  which is the case of a pull request in CI's test jobs, the comparison is skipped and
  says so; and where the two sources are the same file for file, as they are in those
  jobs after a push to main, there is nothing to compare, and it says that.
- **A change that is meant.** A pull request that changes what a gate reports differs
  from its base, and says so in `tests/data/differential_expected.yaml`: the reading, and
  why. An entry counts only in the pull request that adds it, since once merged the base
  has it too. That reading then passes and lists its differences by kind, how many inputs
  part where and the shortest of each, among the run's warnings and on the job's page,
  for whoever reviews the change to read against the reason given. Every other reading
  still fails on a difference, which is how "nothing else changed" is held. An entry for
  a reading that turns out not to differ fails.
- **A reader that is lost.** Each answer has two minutes. A reader that does not answer
  is ended, and the test with it, without the input being cut down: a hang would be
  waited for again at every smaller input, and the smallest would be named as the cause.
  `pytest.fail` does not do that, since Hypothesis takes it for a failing input.
- **A base that cannot be asked.** A reader says at its start which readings its source
  does not have and which it has and cannot make, and the two are not treated alike. A
  reading the base does not have is passed over: it is newer than the base. That is a
  skip, and it is also written on the job's page, since a skip is one line among
  hundreds. A reading that needs a program this machine lacks, pandoc for the round trip,
  is skipped on either side, and only skipped: CI has the program. A reading the base has
  and cannot make is a comparison that was not made: a helper it goes through takes other
  arguments now, or the base needs a dependency that is not installed for the working
  tree. It fails, unless the pull request says in `differential_expected.yaml` that it
  changed what the reading goes through, and then it passes with that said. Both used to
  be passed over, which left a job green that had compared nothing; and a base that can
  be asked for none of the readings is refused outright. A command line that refuses a
  reading's arguments, in a base older than an option the reading passes, is an answer
  like any other and is compared: it used to end the process that was answering.
- **The comparison is held to being one.** Two processes on this source under two hash
  seeds must answer alike on every reading, which also catches a reading that walks a
  set. And twelve lines are changed in a copy of the source, one at a time, and the reading
  that goes through each must differ: among them the mutant the review of #181 found
  alive, the offset of a quotation's lines losing a character at each line break, an
  import that writes no rewording, a finding that points at another file with its line
  kept, which the readings did not compare at first, and a sign of comparison that is no
  part of its number.

Run against main as it was before #181 and #183, it reports the vocabulary reading
changed, on a vocabulary of one entry, and `check` changed; passes over the spelling
reading and the paper's own words, which that base did not have; and finds the other ten
readings the same, the round trip and the abbreviations among them, the second of which
#181's description said and its reviewer ran 1,500 projects to see.

## What the first runs found

Nothing in the gates. The invariants over 6,000 inputs each with the first generator, and
every property at ten times its examples with the second, held on main at 0.2.430.
What turned up is three ways the sentence of a vocabulary conflict is worded by the order
of the entries, which is under Known gaps and held by a test.
