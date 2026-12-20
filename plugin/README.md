# manuscript-guard: the plugin

Skills and hooks for writing a scientific manuscript in which every number can be traced to
its source. The plugin works with the manuscript-guard Python package, which does the
checking. Install the package first (`pip install manuscript-guard`, or with `pipx` or
`uv tool`): the hooks run its `manuscript-guard-hook` command, and the skills tell the agent
which of its commands to run. Without the package, the hooks and the skills do nothing.

The repository is its own plugin marketplace:

```bash
claude plugin marketplace add BasileChretien/manuscript-guard
claude plugin install manuscript-guard@manuscript-guard
```

Each release also writes the skills alone, without the hooks, as
[manuscript-guard-skills](https://github.com/BasileChretien/manuscript-guard-skills), for
Anthropic's plugin directory. Install one or the other: with both, every skill is there
twice.

Alpha, under the MIT licence. The documentation is at
<https://github.com/BasileChretien/manuscript-guard>.

## The skills

One folder each under `skills/`. They take a paper project through its analysis plan,
drafting, results bound to the analysis, the literature, figures, a journal's requirements,
review panels, a co-author's check, the Word round trip and the answer to a journal's
reviewers. Start with `guide` and `project-setup`;
[the skills](https://github.com/BasileChretien/manuscript-guard/blob/main/docs/agent-tools.md#the-skills)
lists each one.

## The hooks

In `hooks/hooks.json`, each running `manuscript-guard-hook`:

- When a session starts: one line on the project's state, and a notice where the plugin
  and the package differ in version, or where the R package installed is older than the one
  the package was released with.
- Before a write or an edit: refuses an edit to a file the toolkit writes itself.
- After a write or an edit: notes the numbers just saved in a manuscript file.
- Before a shell command: holds a command that looks like a submission to the
  submission check.
- At the end of a turn: the first line again, where the turn changed the manuscript or
  what it rests on.

The hooks send nothing off the machine. The checks they run ask the Zotero on the same
machine about the keys the manuscript cites, where Zotero is running.

## What sends data

No check calls a model. The checks ask the Zotero on the author's machine about the keys the
manuscript cites, where Zotero is running, and send nothing off the machine.

Once a day, the first command other than `doctor`, `init`, `serve` or a hook starts an update in
the background: it updates what is out of date and installs what the project lacks, through the
package managers and without asking, except what needs an administrator's rights.
`MANUSCRIPT_GUARD_NO_UPDATES=1` turns it off, and it never runs on a CI runner or with
`--offline`.

Other commands send data only when the author runs them, among them:

- `lookup`, `search`, `references --search` and `audit --lookup` ask public bibliographic
  services, such as Crossref, OpenAlex and PubMed, about the works cited.
- `fetch` and `style` download a reporting guideline's checklist or a citation style.
- `review --run --yes` sends the manuscript to the model providers the author lists in the
  project.
- `deposit --stage` and `--publish` send a bundle to Zenodo or OSF.
- `communicate publish --post` posts to Bluesky or Mastodon.
- A build with citations from Zotero asks the Zotero running on the author's own machine.

[The commands](https://github.com/BasileChretien/manuscript-guard/blob/main/docs/commands.md)
says what each command sends.
