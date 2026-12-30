# Agent tools: Claude Code, Codex and the others

This page is about the part that is optional: the skills and hooks an agent tool can load,
how each tool installs and updates them, and what each one does and does not enforce. The
skills are listed [below](#the-skills). Claude Desktop loads neither: it is given
manuscript-guard's tools through an MCP server ([mcp.md](mcp.md)).

## The Claude Code plugin

The pip package is the whole guarantee and needs nothing else. The plugin adds the parts
that need judgement — setting up a project, drafting, literature verification, figure
review, review panels, answering reviewers — plus hooks that catch mistakes at the moment
they are made.

This repository is its own plugin marketplace. Install once, and the skills and hooks are
there in every project you open:

```bash
claude plugin marketplace add BasileChretien/manuscript-guard
claude plugin install manuscript-guard@manuscript-guard
```

A local clone works as the source too: `claude plugin marketplace add /path/to/manuscript-guard`.
Restart Claude Code afterwards. Skills are namespaced, so they appear as
`/manuscript-guard:project-setup` and so on, and Claude also picks them up by description
without being asked.

The plugin is installed as a copy, so a new version of a skill reaches you only when you
ask for it:

```bash
claude plugin marketplace update manuscript-guard
claude plugin update manuscript-guard@manuscript-guard
```

When the installed copy is older than the command line tool, the session-start hook says so
once, with these two commands and the one that takes the tool back to the plugin's release,
and blocks nothing.

Installed as above, the plugin follows `main`, which moves several times a day. To stay on
[the named release](install.md#the-named-release) instead, add the marketplace at the
`stable` branch, `claude plugin marketplace add BasileChretien/manuscript-guard@stable`: the
two update commands then take a new release only when one is named. Where the marketplace is
already added from `main`, that command is refused: [remove it first](install.md#the-named-release).

Anthropic's plugin directory takes a plugin with hooks only from an organization it has
verified. For it, each release also writes the skills alone, without the hooks, as the plugin
`manuscript-guard-skills`, in
[a repository of its own](https://github.com/BasileChretien/manuscript-guard-skills). Its
skills are these, byte for byte, but nothing is caught at the moment of the mistake, as under
the [tools without hooks](#gemini-cli-mistral-vibe-kimi-code-cli-and-other-agent-tools).
Install one plugin or the other: with both, every skill is there twice. To move from that
one to this, remove it first, with `claude plugin uninstall manuscript-guard-skills`.

To work on the skills themselves, load the directory for one session instead, and edits
apply on the next start: `claude --plugin-dir ./plugin`.

The hooks call `manuscript-guard-hook`, so the pip package has to be on the `PATH` that
Claude Code sees. Outside a manuscript-guard project they find no `paper.yaml` and do
nothing, but for the submission guard where a command names a project (below).

**Five hooks**, and what each is for:

| Hook | What it does |
|---|---|
| session start | One line: the stage, how many findings fail and warn, the questions only the authors can answer that are open, and the title of what `manuscript-guard next` puts first, decided on the same run of the gates. Where a file of the project cannot be used, which file and why, in place of that line. And once, when the installed tool is older than the plugin, a notice with the command that takes the plugin's release by its number, and when the plugin is older than the tool, one with the commands that update it and the one that takes the tool back to the plugin's release |
| before a write | Refuses edits to `results/`, `build/` and generated checklist profiles. These are written by something else, and editing one desynchronises it. Refuses edits to the copy a revision round keeps of the manuscript as it was sent (`revision/round-<n>/submitted/`), and to what the round's note records of it; the points in the note stay open to edits. Refuses edits to the record of what the writing assistant did (`ai-use/`), which the AI-use statement is made from. Puts to you an edit of `literature/attested.yaml` that names an attester, or changes one, an edit of an author's approval or a named person's sign-off under `approvals/`, and an edit of `authors.yaml` that adds, changes or takes away `ai_use`, an author's word for the AI tools used |
| after a write | For a manuscript file, classifies the numbers just saved and names any bound to nothing, while you are still in the paragraph. For an analysis file, says the results are now stale and the Methods may no longer describe the code |
| before a submission-shaped shell command | Runs the submission check and blocks if it fails, or if a file of the project cannot be used and the check cannot run. A command that is exactly the tool, a subcommand and `--help` or `-h`, as `manuscript-guard submit --help`, goes through. Puts to you a `review --run --yes`, which would send the manuscript without asking, an `approve`, which only the author approving can run, a `sign`, which only the person `authors.yaml` names for the role can run, and a `declare`, which only the author declaring can run. Puts to you a `verify --package` of a package this project's `package` or `deposit` did not write in its build folder, or one whose path it cannot read, since the run executes the package's own code |
| end of a turn | When the turn changed a file in `manuscript/`, `analysis/`, `results/`, `figures/` or `literature/`, or `paper.yaml` or `authors.yaml`, shows you the session start's line again, beside what the agent says it did. Blocks nothing: a turn ends with failing findings as it did before. Says nothing after a turn that changed none of them, and nothing under `claude -p` |

The line at the end of a turn compares the files with how the last turn, or the start of
the session, left them. A file saved with the same bytes is no change, and an edit you make
by hand between two turns is counted in the next one. The comparison is kept in your folder
for temporary files, one small file for each session and project: nothing is written in the
project.

**Somebody else's paper.** In a folder marked as
[a paper a journal sent](refereeing.md#a-folder-of-its-own-that-no-model-is-given), the hooks refuse
every shell command and every edit, and so for a command sent from elsewhere that names a path in it.
A session that starts there is told what the folder is, and to open nothing. That holds for Codex too.

**Five decisions are put to you, not taken by the agent.** Sending the manuscript to model
providers without being asked, `review --run --yes`, naming who attested a value read in a
source, `attested_by`, an author's approval of the manuscript, `approve`, a named person's
sign-off of a finding, `sign`, and an author's word for which AI tools were used, `declare
ai-use` or an edit of `ai_use`, are statements only that person can make. Before any of them
runs, the hook answers "ask": Claude Code shows you the call and the reason, auto mode included, and
it goes ahead only if you approve it. The reason names each round the command sends, the
manuscript's or the design's, and the models in `review.models`, or the attester the edit adds.
A command that does several of these things, or sends something else too, is put to you with the
reason for each: your answer lets all of it through, or none. An edit that leaves the
attesters as they were, a value or a date changed beside them, is not put to you, nor a run
with `--dry-run` or without `--yes`, which asks you itself. Under `claude -p`, with nobody to
answer, the call is refused.

The submission guard matches against the **whole command string** rather than a prefix rule,
because `cd example && manuscript-guard submit` and `FOO=1 manuscript-guard submit` both
defeat prefix matching. That is not hypothetical: it is how a submission slipped past the
guard in the project this one learned from. It reads a command whichever tool runs it
(`Bash`, `PowerShell` or `Monitor` under Claude Code), and knows the PowerShell words for
its verbs, `Compress-Archive` and `Send-MailMessage` among them. It knows the command by
each name it is installed or run under (`manuscript-guard`, `mguard`, and the package
as Python runs it: `python -m manuscript_guard`, its modules `.cli` and `.__main__`, and
the folder or either file by its path), and holds a build asked for at the submission stage,
`build --stage submission`, as it holds `build --submission`.

The command is held to the project at the folder the agent is in, and to each other
project it names by a path. So from the root of a repository with the paper in a folder
below, `cd example && manuscript-guard submit`, `manuscript-guard submit example` and `scp
example/build/manuscript.docx host:` are all checked against `example`, and from inside
one paper `cd ../second && manuscript-guard submit` is checked against both. A project the
command does not name is left alone, and a folder held in a variable is not followed.

A hook never breaks a session. Anything unexpected exits silently, because a guard that
crashes on a half-configured project gets removed, taking the guards that worked with it.
A project file that cannot be used, because it does not parse or is not UTF-8, is not
unexpected: `check` names it in a sentence, and the submission guard and the session start
pass that sentence on. A manuscript file that is not UTF-8 is a failing finding of the check
like any other, and the guard blocks on it. The session start and the end of a turn wait 45
seconds for the check, and then say that it did not finish and where the last check that
finished left the project, rather than be cut off by the agent tool at 60 and say nothing.
A check before submission reads each stored PDF's text once and keeps it in `build/.cache/`
until the PDF changes. Outside a project they say nothing, with one
exception: the submission guard holds a command to a project the command names by a path,
as `cd paper && manuscript-guard submit` does when it is sent from the folder above.

### The skills

The same skills come with the plugin under Claude Code and Codex, and `install-skills`
copies them for the other tools (below). Start with `guide`, which works through the
paper with its author from `manuscript-guard next`, and `project-setup`, which starts the
project in conversation when you tell the agent to use manuscript-guard for a new paper; most
of the other skills name the finding codes that should send you to them.

| Skill | For |
|---|---|
| `guide` | the paper worked through with its author turn by turn, from `manuscript-guard next`: each choice put as numbered options, each step handed to its skill |
| `project-setup` | starting a paper project in conversation, each decision put to the authors and written by `setup` as they answered; and the daily loop from analysis to .docx |
| `results-binding` | publishing values from the analysis, and turning a red number into a bound one |
| `analysis-plan` | writing the plan before the analysis, and recording deviations from it |
| `data-sources` | the datasets that could answer the question, how each is reached and on what terms, chosen by the author |
| `data-dictionary` | deciding what a study collects, one defined entry per variable, held to the plan |
| `methods-review` | the methods of studies of the same question, judged against published standards, and what the plan takes from them |
| `manuscript-writing` | prose that reads as written |
| `methods-writer` | Methods that describe the code that was actually run |
| `literature-verify` | a number from a paper, with its verbatim quote and stored source |
| `literature-currency` | whether a cited work is still the one to cite: the claim framed, the searches run and recorded, two readings, and the rules' decision; and a claim to be first, or that no study has looked at something, held to a recorded search for the earlier study |
| `literature-topics` | the topics the paper means to cover, listed before the first search, each ending in the paper or in a recorded decision, and each search kept as it ran |
| `figure-review` | looking at a rendered figure and recording what was seen |
| `figure-design` | a figure's look and palette, chosen with the author, readable by every reader |
| `journal-profile` | choosing a journal with the author, and encoding its rules |
| `reporting-checklist` | STROBE, CONSORT, PRISMA and the rest, retrieved rather than remembered |
| `review-panel` | an internal review panel, recorded and answered |
| `co-author-checking` | the question no gate can ask, put to a person who can answer it |
| `related-outputs` | the earlier abstract, preprint or article on the same data: its numbers compared, its differences explained, the overlap disclosed |
| `word-roundtrip` | a co-author's Word edits, back into the source |
| `reviewer-response` | the point-by-point response to a journal, checked against the revision |
| `submission-pack` | everything the journal asks for, and the covering letter, begun with what is on record |
| `research-communication` | the slots of a post, a press release or a lay summary filled from the paper's brief, with no number or claim the paper does not make |
| `paper-audit` | a paper that was not written with this toolkit |

### Whether each skill fires when it should

`evals/`, beside the plugin rather than in it so that installing the plugin copies none of
it, holds the cases `claude plugin eval` runs against a copy of this checkout's plugin.
Each case is a prompt and its graders:

- **routing:** a request each skill is for;
- **near-miss:** a request that sounds like one skill's neighbour and is not;
- **negative:** a request no skill of ours is for;
- **proportionality:** a small request that must not start a skill's whole workflow.

The routing cases also carry a judged outcome, so a run with and without the plugin shows
what each skill adds over the model alone.

The suite is run by hand, never by pytest or CI. Tests never call a provider, and an agent
never decides pass or fail. It needs Claude Code 2.1.269 or later. The two proportionality
cases grant Bash, which on Windows runs only under WSL2. `claude plugin eval` reads a suite
only from inside the plugin it runs, so `tools/run_skill_evals.py` copies the plugin and the
suite into a folder of their own and runs it there, with the report kept local. A routing
case whose prompt speaks of a finished project, "my analysis script", starts in a copy of
the worked example that names no skill: without its `AGENTS.md`, and without the whole-line
comments of its YAML files. Its bindings and emitter calls still show the toolkit in use, to either
arm. The script puts the copy beside the cases, the case's `scaffold.sh` copies it in, and
the script passes `--scaffold` for that. From the repository's root, the arguments after
`--` going to `claude plugin eval`:

```bash
python tools/run_skill_evals.py -- --ablation with-without --runs 3 --model <model> --max-cost-usd <budget>
```

A run is paid at API prices, or counts against a subscription's usage, and is 168 runs at
the size chosen (28 cases, 3 runs, 2 arms): run one case once first (`-- --case <name>
--runs 1 --ablation none`) to measure it. The results and the report are written to a new
folder under `evals/results/`, which git ignores, and not into the copy, which is deleted when
the run ends; the script chooses the folder, and refuses `--output-dir`. The copy is of the working tree as it is: record a run made on a clean checkout. Record each run's date, model and
result in DESIGN.md, and run it again whenever a pull request changes a skill's name or
description.

## Codex

Codex installs the same plugin from this repository, with the same skills and the
same five hooks. After the pip package:

```bash
codex plugin marketplace add BasileChretien/manuscript-guard
codex plugin add manuscript-guard@manuscript-guard
```

For [the named release](install.md#the-named-release), add the marketplace at its branch
instead: `codex plugin marketplace add BasileChretien/manuscript-guard --ref stable`.

Neither command needs a login. Start a new Codex session afterwards. Both need the `codex`
command line tool; the desktop app on its own may not put it on your `PATH`.

Codex keeps a copy of the plugin, as Claude Code does. For the install above, from GitHub,
one command takes a new release, refreshing the marketplace and the installed plugin with
it:

```bash
codex plugin marketplace upgrade manuscript-guard
```

Upgrade the pip package at the same time. Codex may also refresh the copy without being
asked: its program carries an automatic upgrade of marketplaces, and when that runs was not
observed. Either way, when the plugin and the tool are at different releases, the
session-start hook says so once, with the command for the one that is behind. It says
nothing where either version is not plain dotted digits (`0.0.1-rc1`, say), nor where the
installed tool is older than 0.2.260, which has no such check.

**Codex runs a hook only after you have trusted it.** By Codex's documentation, it warns at
the start of a session that hooks are waiting for review, and `/hooks` is where you read and
trust them: there are five, each a `manuscript-guard-hook` command. Until you do, nothing is
caught at the moment of the mistake. `check` and `build` run every gate either way.

| Hook | Under Codex |
|---|---|
| session start | As above |
| before a write | Codex edits files by applying a patch, which may write several files. A patch that adds or changes a file in `results/`, `build/`, a generated checklist profile, a revision round's copy of what was sent or the writing assistant's record, or moves a file into one, is refused whole, and the reason names those files. A patch that only deletes one is not refused |
| after a write | Each manuscript file in the patch that holds an unbound number, and each analysis file, gets its line |
| before a submission-shaped shell command | As above, except a `review --run --yes`, which is refused (below) |
| end of a turn | As above, shown as a warning. Under `codex exec` too: nothing there tells it apart from a session |

**Under Codex the two decisions are refused, not asked.** Codex reads a hook's "ask" and does
not support it yet: by its documentation it marks the hook as failed and lets the call go
through. So where the hook cannot tell that Claude Code sent the event, it refuses the call
with the same reason, and you run the command or make the edit yourself. Claude Code is told
apart by what it gives a hook (`CLAUDE_PROJECT_DIR`, and an event with no `turn_id`, which
Codex sends with every tool call); any other tool is refused, the direction in which you are
not bypassed.

What Codex does not enforce. `check`, `build` and `submit` hold whatever the hooks do:

- By its documentation, a hook you have not trusted, or one whose definition changed since
  you trusted it, is skipped.
- The write guard sees a patch. A file written by a shell command is not seen, as under
  Claude Code.
- Codex's own documentation calls tool hooks "a useful guardrail, not a complete enforcement
  boundary", and says some tool paths can opt out of them.

**Codex runs commands with the network off.** A command that sends something (`lookup`,
`audit --lookup`, `search`, `references --search`, `fetch`, `style`) needs network access,
which Codex's agent asks you for and which lasts one turn; your yes to what the command sends
is not that access. Where a lookup reaches no host before anything is answered, it sends
nothing more (an audit keeps what its lookup cache holds) and says so once, and, under Codex,
that the agent needs network access for the turn: give it, then have it run the command
again, or run the command in a terminal of your own. Codex says
its network is off by setting `CODEX_SANDBOX_NETWORK_DISABLED=1` in the command's environment,
which the message reads. Seen in a Codex session on Windows (2026-12-16): network granted for
one turn, gone at the next, and every registry unreached. Read from Codex's program, not seen:
that it sets the variable.

How far this has been checked. Seen: the install, from GitHub by hand and from a checkout on
every pull request; the upgrade taking an installed copy from one release to the next; and
the hooks answering input shaped as Codex's source builds it. Not seen, because it needs a
login: a Codex session in which a skill is loaded, a hook is trusted or a hook fires. That
includes the session-start notice, which depends on Codex telling the hook where the plugin
is, as its documentation says it does, and the line at the end of a turn, which is read from
Codex's source.

## Gemini CLI, Mistral Vibe, Kimi Code CLI and other agent tools

By their own documentation, these tools read skills from a folder, `.agents/skills`, in your
home or in a project. After the pip package, one command copies the skills there:

```bash
manuscript-guard install-skills              # for you, in every project: ~/.agents/skills
manuscript-guard install-skills --project    # for one paper: .agents/skills in that project
```

Start a new session of the agent tool afterwards. `--dir <folder>` copies them anywhere
else, for a tool that reads another folder.

**It never writes over what it did not write.** The folder in your home is shared with every
other skill you have. A skill of yours with the same name as one of these is left as it is
and named, the others are copied, and the command exits 1; `--project` copies into the
paper's own folder, where nothing else is. A copied skill you have edited since is left too:
to take the new release of it, delete its folder and run the command again. What the command
may replace is recorded in a stamp beside the skills, `.manuscript-guard.json`. Leave it
there, and commit it with the skills if you commit them. If the command cannot read it, it
stops and touches nothing.

**To update,** upgrade the pip package and run the same command again. Until you do, `check`
and `build` say so: when a copy in either folder is from another release than the tool, one
line follows their own output, with the command to run.

**To check or remove them,** add `--verify` or `--remove` to the same command, with the same
`--project` or `--dir` if you gave one:

```bash
manuscript-guard install-skills --verify            # which copied skills are as they were copied
manuscript-guard install-skills --remove --dry-run  # what would be removed
manuscript-guard install-skills --remove            # remove them, then the stamp
```

`--verify` changes nothing. `--remove` takes away each skill whose files are still as they
were copied, then the stamp. A skill you have edited is named and left, and the stamp is
kept with that skill alone in it. That stamp draws no line from `check` or `build` about
another release. Delete the skill yourself if it should go, and the stamp with it: left
behind, the stamp still lists the skill, and `--verify` says it is no longer there.

**There are no hooks under these tools.** Nothing is caught at the moment of the mistake.
`check`, `build` and `submit` hold as they do everywhere, so an edited results file or an
unbound number is reported when one of them next runs.

| | Skills | `AGENTS.md` | Hooks |
|---|---|---|---|
| Claude Code | plugin | read where there is no `CLAUDE.md` | five |
| Claude Code, `manuscript-guard-skills` | plugin | read where there is no `CLAUDE.md` | none |
| Codex | plugin | read | five, once you have trusted them |
| Gemini CLI | copy | read once a setting lists it | none |
| Mistral Vibe | copy | read in a folder you have trusted | none |
| Kimi Code CLI | copy | not confirmed | none |

For Gemini CLI the setting is `context.fileName`, in `.gemini/settings.json` of the project
or of your home:

```json
{ "context": { "fileName": ["AGENTS.md", "GEMINI.md"] } }
```

A Codex user without the `codex` command can use the copy in place of the plugin, and then
has no hooks. With both, Codex has every skill in two places it reads, the plugin and the
folder. What it then shows was not watched.

How far this has been checked: Gemini CLI 0.58.0 listed the skills from a project's
`.agents/skills`, all fourteen that were there when it was run. That it reads the folder in your home, and that Mistral Vibe and Kimi Code
CLI read either, is from their own documentation and has not been watched. What each tool
does with `AGENTS.md` is from its documentation too, and for Kimi Code CLI that documentation
was not found to say. No skill has been used in a session of any of the three.

## AGENTS.md

Among the files `manuscript-guard init` writes is an `AGENTS.md`: the rules of the project
on one short page, for any agent working in it. Going by each tool's own documentation,
Codex reads that file on its own, Mistral Vibe does in a folder you have trusted, and Claude
Code (2.1.277 or later) does where there is no `CLAUDE.md` in the project or above it.
Gemini CLI reads it once `context.fileName` in its settings lists `AGENTS.md`. None of this
has been watched in a session. It is advice to the reader; the gates are what holds.

[Back to the README](../README.md)
