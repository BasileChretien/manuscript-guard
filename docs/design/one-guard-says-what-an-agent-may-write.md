# One guard says what an agent may write

Two things write a paper's files for an agent: the agent tool, through its own edit, and the engine,
for the assistant of the desktop app. The first is met by a hook. The second runs in the app, where
no hook fires. If each had rules of its own, a file protected in one would be open in the other as
soon as somebody added a rule and forgot the second place. So there is one function,
`guard.asked`, and both ask it. It gives one of three answers, each with why: allowed, refused, or
put to the person, for a write that says what only they can say. The rules are in `guard_rules.py`.

The hook gives the answer on, as each agent tool reads one, and nothing it says has changed.

## What cannot be told

A hook lets it through. It stands in a session that is not its own, over papers that are half set
up, and an author whose work it stopped over a file it could not read would take the hooks out,
with the rules that were working.

For the assistant the answer is no. One change waits for one person, and a no costs them a
sentence. So the engine asks with `strict`, and gets a yes only where each rule was asked and could
answer:

- the change is a whole text for one file, by its whole path. A stretch to replace, or a patch, may
  not fit the file, and a rule then reads only the lines that change;
- the file is there, and is asked about by the name its folder lists it under. A link, another case
  or a dot at the end can make a name another file's, and the rules read the name;
- the file is in a paper whose `paper.yaml` can be read and says where each folder is, since
  `results/` may be anywhere;
- what the file holds is UTF-8, and a YAML file can be read before the change and after it;
- no rule fails.

"Put to the person" is a no as well for whoever cannot put it to them.

Rejected: a flag in each rule, passed down to each place that gives up. There are a dozen of those,
and the next one would be written by somebody who thinks of the hook. The conditions are looked at
once, before any rule, and a rule that raises is a no whatever it raises.

What a refusal says goes back to the model. It names a file from the paper's folder, never by its
whole path, which holds the name of the person at the computer; and of a rule that failed it gives
the kind of error, and none of its words. Of a file that does not parse it gives the line alone, and
of a folder that cannot be used the name of its setting (round 1 of #1324): the YAML reader quotes
the line it stopped at, which was a folder of the person's in `paper.yaml` and a reviewer's words in
a round's note. Rejected: taking the quoted line out of what the reader says, since it quotes a word
as well. `*Unclear*` with its last star forgotten is "undefined alias 'Unclear'".

## Where a proposal may go

The guard says which files a tool writes and which words are a person's. Its list of what is left,
which an agent may write with the author looking on, is as long as a paper's folder: `paper.yaml`,
`authors.yaml`, the references, the analysis code, the notes an agent is given. The assistant needs
none of these. So before the guard is asked, a proposal is held to a short list
(`serve/proposed.py`):

- **the paper's text**: the files `text/files` lists for an editor, by the names it lists them
  under, and in the paper's own folder. A table the analysis wrote is not one. Nor is a file an agent
  is told what to do in (`AGENTS.md`, `CLAUDE.md`), which would let a model write its own orders for the
  next one; nor a file in the folder of the results, the literature or the figures, where a paper keeps
  one inside its text's; nor, where the text is kept in the project's own folder, any file but the main
  text and the supplement, since each Markdown file of the project is then listed as text;
- **the answers of the open round**: in the note of the last round, a point's `response`,
  `changed` and `rebutted`. The rest of the note stays as it is, but for blank lines: the
  reviewers' words, what was sent and the authors' own comments are the same to the letter, and
  the note is still a round's after.

What is on neither is refused, known to the guard or not. The two are apart on purpose. With the
list taken out, a change to `paper.yaml` would pass the guard; with the guard taken out, a paper
that keeps its text in the project's own folder would have the copy of what the journal received
among its texts. `tests/test_proposed.py` holds both.

What a proposal may say there, and how it gets into the file, is in [The person takes a change the
assistant proposes](the-person-takes-a-change-the-assistant-proposes.md). The answer is asked for again
when a proposal is accepted, since the paper may have changed.
