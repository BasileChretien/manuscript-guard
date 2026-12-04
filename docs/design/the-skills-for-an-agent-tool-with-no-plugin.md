# The skills, for an agent tool with no plugin

Claude Code and Codex install the skills as a plugin from this repository. Gemini CLI,
Mistral Vibe and Kimi Code CLI have no such route here. What they share, with Codex too, is a
folder: each reads skills from `.agents/skills` in a project and in the user's home. So
`manuscript-guard install-skills` copies the skills there (`--project` for the project you
are in, `--dir` for any other folder), and one command serves every such tool.

**One source.** The skills live in `plugin/skills` and nowhere else in the repository. The
wheel takes those files as `manuscript_guard/skills` when it is built (`force-include` in
`pyproject.toml`), and in a checkout `skillcopy.shipped()` returns `plugin/skills` itself. A
copy kept under `src/` would have been a second source. Three tests hold this: the package
directory has no `skills/`, a wheel built in the test carries every file of `plugin/skills`
byte for byte, and CI's wheel job compares the wheel's file list with what git tracks.

**The copy is exact, and so are its names.** A skill is copied as it is, under its own name:
the Agent Skills specification wants a skill's name to be its folder's, and the gates' hints
name the skills. Prefixing them would have meant rewriting each file on the way out, and the
copy would no longer be the source.

**Nothing that is not this tool's is touched.** The folder in the user's home is shared with
every other skill they have. Each copy leaves a stamp beside the skills,
`.manuscript-guard.json`, with the release and a digest of every file. A later copy replaces
a skill only if the stamp lists it and its files still have those digests, and removes one
that a newer release dropped on the same condition. A folder the stamp does not list, one
edited since, a link or a junction, or a file where a folder should be, is left as it is and
named, with what can be done about it, and the command exits 1. This is the rule the round
trip settled on: refuse rather than guess.

The stamp says which folders may be removed, so it is believed whole or not at all. A name
in it is used as a path: one that is not a single lower-case folder name (a path with `..`,
an absolute one, an upper-case twin of a real skill, which on Windows is the same folder)
makes the whole stamp unreadable, as do another schema, a missing field and broken JSON. And
a stamp that is there and unreadable stops the command before it writes anything, the stamp
included. It may be a later release's, and a new stamp over it would make every folder there
someone else's for good.

**A skill that is already there is not written again.** A folder that holds the text of the
skill that is coming is left as it is and recorded, whatever the stamp says of it. Writing
it again changed nothing in the text and did harm around it: a folder of the user's own with
the same text was written over, a copy with the line endings git gave it showed every file
as modified, and a folder in use was emptied. So a run with nothing to change writes
nothing but the stamp.

**A copy that stops half-way is finished by the next.** The stamp is written last. A skill
that does have to change is copied into a folder made for the purpose beside it, what stood
in its place is moved aside whole, and the copy is moved in; nothing is removed file by
file, and nothing that was already there is touched to make room. A folder that cannot be
moved, as one that is some program's working directory cannot be on Windows, stops the
command with the skill whole. Where the copy cannot be moved in, what was moved aside is
moved back. So after a copy that stopped, a file held open or an interrupt, each skill is
either as the old stamp describes it or as this release has it, and the next run takes
both. One skill can be missing instead: where the interrupt fell between the two moves, or
where the move back failed as well. What is gone then is a copy this tool made, and the next
run writes the skill.

**The digests are of the text, not of the bytes.** CRLF is read as LF. A copy committed with
a project and checked out by git on Windows comes back with the other line endings; with
digests of the bytes all fourteen read as changed, and stayed so for good.

**A copy goes stale, and the gates' own commands say so.** `pip install --upgrade` renews
the tool and leaves the copy. A hook could say so, and these tools run none of ours. What
every agent runs, under any tool, is `check` and `build`: after either, a stamp from another
release gets one line on stderr with the command that renews it, or, where the copy is the
newer, the command that upgrades the tool. It is printed after the command has finished and
changes neither its output nor its exit code, and a stamp that cannot be read says nothing.
The gates themselves do not look at it: a stale skill is not a finding about the manuscript.

`MANUSCRIPT_GUARD_USER_SKILLS` names the user's folder where it is not `~/.agents/skills`.
The test suite sets it to a folder that does not exist, so that a run never reads the copy
of whoever is running it.

**The skill folders are held as files, too.** What an installer, an agent tool or a reader
relies on is tested in `tests/test_plugin.py`, so that an edit does not break it quietly:
every folder under `plugin/skills` holds a `SKILL.md`, since one a level deeper is skipped
by every tool that follows the Agent Skills layout; every finding code a description says it
answers ("Use when check reports ...") is one the package holds, and no code is answered by
two skills; a description holds no `<` or `>`, and no skill's name holds "claude" or
"anthropic"; the only folder called `skills` is the plugin's, since some installers take one
at any depth; `plugin/` holds its manifest, its hooks and the `SKILL.md` files and nothing
else, with no link out of it, so that a script added to a skill folder, which
`install-skills` would copy onto users' machines, is a decision; and no skill pipes a
download into a shell, installs a package, turns off a safety switch or the sandbox, or
shows `review --run` with `--yes`. Two rules are not tested: that no skill chooses the
language the user is spoken to in, and that none tells the agent to add a reference to the
paper. Each was read by a pattern, and in two rounds of review each pattern was found both
missing a sentence that gives the instruction and failing one that keeps the rule. The
first missed "Always respond in English."; widened, it took "Respond to each reviewer point
in English, as the journal asks" for a choice of the user's language, and its exception for
a negated sentence let "If the user has not said otherwise, always respond in English."
through. The second missed "Add the missing reference to the paper."; widened, it took "Ask
the author to add the reference to the paper" for the agent adding it. A sentence that
gives such an instruction is a reviewer's to catch.

**A skill stays a size an agent reads whole.** The Agent Skills specification recommends a
`SKILL.md` body under 5000 tokens and under 500 lines (agentskills.io, Specification,
"Progressive disclosure", read 2026-10-15), since the whole body is loaded when the skill is.
`tests/test_plugin.py` holds every skill to both, counting a token as four characters; a
skill over them is named in `OVER` with the reason until it is brought under, and the list
may only shrink. `word-roundtrip` was 6869 tokens. What it needs only sometimes, the
refusals of `import` and the handling of comments and several co-authors, went to two pages
under its `references/` folder, which the skill points to where it needs them; it is now
4071. The plugin may hold such pages, one level down, and nothing else besides the skills,
its manifest and its hooks. Every link in a skill or a reference page resolves inside the
plugin, and every path a skill names (a code span or a link holding a folder) is found: in
the skill's folder, in the example, in what `init` makes, or in the package. The paths that
name what the tool writes, an example of a name, or no path at all are listed by name with
the reason, and a listed path no longer named fails the test too.
