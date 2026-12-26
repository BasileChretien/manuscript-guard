# A paper started in conversation: `setup`

An agent told to "use manuscript-guard" for a new paper had `init` and five `set` keys to
work with, and the rest by hand: it asked what it remembered to ask, left out the
registration or the data's folder, and wrote `authors.yaml` as it understood the names it was
given. The author had to read commands to know what had been done. Starting a paper is now a
conversation whose questions the package decides and whose answers the package writes
(brief of 2026-11-27): the author makes every decision, in question boxes where the agent tool
has them and as numbered questions where it does not, and never types or reads a command.

**Basile's answers** (question boxes, 2026-11-27; each the recommendation but the fifth):

| Question | Answer |
|---|---|
| 1. The deterministic part | a new command, `setup`: `questions` lists what is open for the folder, `apply` writes the project from the answers, blanks only |
| 2. The skill that leads | project-setup, its guidance per question under `references/`; guide's `start` hands over to it |
| 3. The answers | kept as `design/setup.yaml`, committed: a dated record nothing gates on, from which an interrupted conversation resumes |
| 4. When they are written | all at once, after one read-back and one yes |
| 5. The study's design, ten options for a box of four | the author describes the study, and the agent offers the three that fit best and "None of these" |
| 6. The analysis language | recorded, and the machine checked for it; no starter script |
| 7. Where the data are | each answer routed, and the data kept out of git where they may not be published |
| 8. The journal | asked at setup, "later" allowed |
| 9. The authors | names, affiliations and the corresponding author now; funding, interests, roles, statistician and ethics lead last, each skippable |
| 10. Another language than English | allowed, with what holds said |
| 11. A project under way | the same conversation, its blanks only |
| 12. The repository | git, public or private, the workflow, each asked where it applies |

**Questions.** `setup.ask(folder, answers)` is a pure function of what the folder holds
(`setup.read_folder`: `paper.yaml`'s settings, whether `authors.yaml` is still the
placeholder, the papers in the folder, the languages of `analysis/`, the repository, the
profiles `set target_journal` takes) and of the answers so far. Each question is one decision,
named by the place in `design/setup.yaml` its answer is written at (`language`, `data.where`),
in a fixed order (`setup.questions.QUESTIONS`). It is open where neither settles it; it waits
where it turns on another still open (the guidelines on the design, the roles on the authors,
the data's folder on where the data are); it is known where the folder has decided it; and it
is not asked where it does not apply. Its options are values that may be written there, each
with what it changes, and an option is recommended only where the folder or a rule gives one:
the one Word paper in the folder, the one guideline of a design, drafting for a paper written
already. An answer is held to the schema (`setup.schema.json`) and then to what a schema
cannot say (an ORCID iD's check digit, an author named for a role, a data folder inside the
project and not one of the toolkit's own, a title `init` would refuse); one that fails keeps
its question open with the reason.

**Answers in a file.** The agent writes the answers with its file tools, so that no title, name
or affiliation passes through a shell, whose quoting differs between PowerShell, `cmd.exe` and
a POSIX shell; and the file is the record a later session resumes from.

**Apply.** Nothing is written while a question is open. Then every edit of `paper.yaml` is run
on the text it will be made from (the file as it is, or as `init` writes it,
`scaffold.paper_text`) and read back, and `authors.yaml` is written as text and read back as
the authors given and held to its schema, before anything touches the disk; one refused stops
all of it with the files as they were, as do a Word paper with no pandoc to bring it in and a
`paper.yaml` that `set` would refuse to replace (read-only, a link). Then, in order: `init` (or
`init --from` a Word paper), which writes the authors as answered in a new project, so that a
conversion refused writes nothing, then the settings through `paper_edit` (`edit`, and
`edit_child` and `edit_block`, which keep every comment as `set` does), the title in the
manuscript's header where that is `init`'s own, `authors.yaml`, the journal's profile from the
template, `.gitignore`, `git init` once none of the authors' files is left to write, the
workflow, and the date in the record. A setting held already is never replaced: it is kept and
said, and a change is `set`'s, with its guard. `--dry-run` says the same list and writes
nothing. Then the machine is asked for what the analysis language needs (`setup.tools`: R with
`jsonlite`, `digest` and `manuscriptguard`, with a time limit), and the steps that follow are
named with their skills (`setup.steps`), a step only a person may take (registering the vault)
said to be theirs.

**The skill.** project-setup runs the loop: `setup questions --json`, the questions put, the
answers written, again until `ready`, the read-back from `apply --dry-run`, one yes, `apply`,
then the steps handed on. guide hands a folder with no project to it rather than putting
`next`'s `start` choice, whose options stay for an agent that has no skill.
