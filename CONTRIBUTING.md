# Contributing

Thank you for looking. **This project is alpha and published to be criticised** — the most
useful contribution right now is telling me where the reasoning is wrong, not a pull
request against an interface that will change.

## Issues

Open an issue for a gate that passes what it should have caught, a false alarm, a crash,
or a document that builds wrong, with the smallest manuscript or fragment that shows it
and the output of `manuscript-guard check`. For a gate, `manuscript-guard report-issue
--about <gate> --flagged` (or `--missed`) writes that report for you to read and post
([docs/failures.md](docs/failures.md)). A security problem goes through the repository's
**Security** tab instead, as SECURITY.md says.

## What is most welcome

1. **A gate that is wrong.** Either direction: a number it flags that is not a defect, or a
   defect it waves through. The second is worth more. If you can write the failing case,
   `tests/test_corruption.py` is where it belongs.
2. **A claim in [DESIGN.md](DESIGN.md) that the code does not honour.** Several have been
   found this way, and each one was a real defect hiding behind flattering prose.
3. **A reporting guideline or journal whose requirements this cannot express.** RECORD 6.1
   is in because the toolkit forbade a table the guideline requires.

## The rules the code follows

- **A gate is deterministic and testable.** Anything that constitutes a guarantee lives in
  the pip package, with tests. An agent may help write a sentence; it never decides whether
  the manuscript is clean.
- **A gate without a test proving it catches the failure it claims to catch is not
  finished.** Add the failure to `tests/test_corruption.py`, not just a happy-path test.
- **A classifier rule names values, not shapes.** Every rule needs `accepts` *and* `rejects`
  cases in `tests/data/rule_cases.yaml`; the build fails without them. Read the header of
  that file first — it lists the eight times this rule was learned the hard way.
- **A rule that reads text is held over generated inputs.** `tests/test_properties.py` holds
  what every reading owes its input, on manuscripts drawn by `tests/generated.py`, and
  `tests/test_differential.py` reads the same inputs with the source your change is to be
  merged into and with your own. A difference fails; a pull request that means to change
  what a gate reports says so in `tests/data/differential_expected.yaml`.
- **Known limits are documented.** A gate whose limits are undocumented gets trusted beyond
  them, so [Known gaps](docs/design/known-gaps.md) is corrected in the same commit as the
  code, and `python tools/known_gaps_index.py` writes its titles again.
- **A claim says what it rests on.** A statement in the docs or a pull request rests on a
  deterministic test green in CI, a measurement on real inputs (dated, negative results
  included), the author's use on a real manuscript, or someone else's, and says which.
  Tested, committed, reviewed, merged and released are different statements. DESIGN.md,
  "What a claim rests on", has the rest.
- **No absolute paths, no author-specific configuration**, and no assumption that Claude
  Code is present.

## The licence of a contribution

A contribution is made under the project's licence, MIT ([LICENSE](LICENSE)), as the rest of
the code is. Each commit ends with a sign-off, which `git commit -s` adds:

```text
Signed-off-by: Your Name <you@example.org>
```

It says that you wrote the change, or have the right to submit it under that licence, in the
words of the [Developer Certificate of Origin](https://developercertificate.org/). A change
written with an agent's help is signed off by the person who read it and answers for it. A
pull request whose commits have no sign-off is asked for one.

## Versions

The package and the plugin are one release with one number, written in four places, all of
which `tests/test_version.py` checks: `version` in `pyproject.toml`, `__version__` in
`src/manuscript_guard/__init__.py`, and `version` in `plugin/.claude-plugin/plugin.json` and
`.claude-plugin/marketplace.json`. A pull request leaves the version line in each of the four
exactly as `main` has it; the rest of those files is yours to change like any other. The
maintainer raises the number on `main` after merges that change `src/` or `plugin/`. That
bump is the one pull request that changes those four lines, and it changes nothing else (but the
R package's number and the release's day, below), so there is no number to ask for. A branch that already carries a bump puts `main`'s lines back,
and the files `python tools/r_version.py raise` wrote (below).
It used to be the pull request's to write: two open branches then carried the same number,
which git merges without a conflict, the second under a number already released, and `main`
passed the number of a pull request that was waiting for its review. The number still has to
move, on `main`: a change released under the old one is invisible to `pip install --upgrade`,
which decides on it, and a plugin that moved alone would leave an installed tool behind the
skills that call it.

The R package has a number of its own: the release in which `r/manuscriptguard` last changed. A
pull request that changes it runs `python tools/r_version.py`, which records in
`src/manuscript_guard/data/r_package.json` that it changed and waits for a release, and leaves
DESCRIPTION's `Version` alone. The maintainer's bump runs `python tools/r_version.py raise` once
the four lines are written: where a change waits, it raises the R package's number with them,
in DESCRIPTION, `R/emit.R` and the record, and where none does it changes nothing of it. Every
bump runs it: it also records the release and its day, in UTC, in
`src/manuscript_guard/data/release.json`, which `manuscript-guard cite` gives the day from. Run before
the four lines are written, or before a merge of `main` is committed, it refuses; run `git fetch
origin` first, since it compares with `origin/main`, and take `main` by a merge, not a squash.
`tests/test_r_package.py` fails on a change not recorded, and, in CI's `old-against-new` job, on a
bump that leaves one waiting, records no day, or moves the number to a release out before the
change, and on a change that moves the day and releases nothing. A bump green before a pull
request that changes the package merged is merged with main first: merged as it was, it turns
`main` red and is not published, and the next bump raises both.

The VS Code extension, `editors/vscode`, has a number of its own in the same way: the release
in which it last changed (0.0.0 until its first). A pull request that changes it runs `python
tools/r_version.py` too, which records the change in
`src/manuscript_guard/data/vscode_extension.json`, and the bump's `raise` writes the release's
number in its `package.json` and `package-lock.json`. `tests/test_vscode_extension.py` holds it
as `tests/test_r_package.py` holds the R package. CI's `vscode-extension` job installs it with
`npm ci`, compiles it and packages the `.vsix`; publishing it is the maintainer's.

## Releases on PyPI

Every number on `main` goes to PyPI, with nobody's click. When a push to `main` raises the
version in `pyproject.toml` to one PyPI does not have, and CI has passed on the commit that
push left `main` at, `.github/workflows/publish.yml` builds the wheel and the source
distribution from that commit, tags it `v` and the number (`v0.2.431` for 0.2.431), makes
the GitHub Release, and uploads them. So the maintainer's bump is the release, and a pull
request, which leaves the version line alone, never is one. The release starts when CI on
`main` finishes, an hour and a half or more after the push, so a version can be on `main`
some time before PyPI has it.

A release on PyPI is permanent: a version can be withdrawn, and never replaced or used
again. So a push that leaves the number alone releases nothing, nor does one that lowers
it, as a bump taken back does, and a number PyPI already has is not released twice
(`.github/scripts/release_decision.py`, with its cases in `tests/test_packaging.py`). The
workflow runs in this repository only, so a fork does not tag itself. It cannot be started
by hand, because a run by hand builds whatever `main` holds at that moment, and after a
later merge that is not the commit the number was raised on.

The tag is pushed with a deploy key of this repository. GitHub refuses a run's own token a
tag on a commit that adds or changes a file of `.github/workflows` against `main` as it
stands, whether the release makes the tag, the API of git references or `git push`, and that
token can never be given the right to. A release waits for CI, and `main` often changes a
workflow in that time: 0.2.499 and 0.2.559 never reached PyPI for it. The key's private half
is the secret `RELEASE_DEPLOY_KEY` of the `release` environment, set once:

1. Make a key without a passphrase:
   `ssh-keygen -t ed25519 -N "" -C "manuscript-guard release tags" -f release_key`.
2. In the repository's settings, under Deploy keys, add `release_key.pub` with **Allow write
   access**.
3. Under Environments, make `release` (or open it: a release run makes it, empty, where it is
   missing) and limit its deployment branches to `main`. Add the secret `RELEASE_DEPLOY_KEY`,
   the whole of `release_key`. Delete both files.

The key can write any branch here, so the one job that holds it has no right of the token and
runs only git and ssh. The release is then made by another job, with the token, on the tag,
and GitHub is not told the commit. Until the secret is set, a release goes as it did before:
the run's token makes the tag with the release, where GitHub lets it.

When a release does not go through:

- A run that says CI did not pass on the commit releases nothing yet. Where the failure
  was not the code's (a runner lost, a download that timed out), re-run CI's failed jobs
  on that commit, on the Actions page: when CI's run passes, the release starts again by
  itself. Where it was, merge the fix and raise the number again. The fix's push leaves
  the number as it was, so it releases nothing, and the number that failed is passed over.
- A run that failed is finished by re-running its failed jobs, on the Actions page. That
  builds the same commit, and makes the tag and the GitHub Release only where they are
  missing. So is a run GitHub cancelled, by re-running all its jobs: the GitHub Releases are
  made one at a time, a second release's job, not its whole run, waits behind the one that
  is going, and a third release in those minutes cancels the one waiting. The tag before a
  release is pushed without force, which git refuses where a run has pushed it first.
- A run whose release failed with `HTTP 403: Resource not accessible by integration` had no
  key, and GitHub refused its token the tag (above). Set the key, then re-run all its jobs:
  the job that tags succeeded without the key, so re-running the failed jobs alone does not
  run it again.
- A run whose job that pushes the tag failed, on a key `ssh-add` cannot read or a push GitHub
  refused, holds a key that is no longer this repository's deploy key. Make a new one as
  above, then re-run the failed jobs. The release waits for its tag, and is not made with the
  run's token instead, which would go through only where no key is needed.
- A run that says the commit it replaced cannot be read followed a forced push to `main`.
  It releases nothing, since nothing says that push raised the number. If it did, raise
  the number again in a commit of its own: that next number is the release, and the one
  passed over is never published. The same holds where GitHub's record of the pushes to
  `main` shows no single push leaving it at the commit.
- An upload that stopped after one of its two files is not finished by this workflow.
  PyPI then has the version, so a later run releases nothing, and a re-run of the failed
  job fails on the file already there. Raise the number again: the next release carries
  both files.

The upload carries no password and no token. PyPI trusts that one workflow file, in this
repository, in the `pypi` environment. That pairing is set on PyPI: as a pending publisher
of the maintainer's account until the first release, and in the project's publishing
settings after it. Renaming the file, or the environment, breaks the upload until PyPI is
told.

The description PyPI shows is built from the README, with each relative link and picture
pointed at the repository at the release's tag (`[tool.hatch.metadata.hooks.fancy-pypi-readme]`
in `pyproject.toml`), since a page on PyPI has nothing beside it. `tests/test_docs.py` builds
a wheel and reads its description for a relative target left in it, in the forms its
`relative_targets` names.

## The named release

Someone trying the tool needs one release to install, report against and come back to, and
the releases above come two or three a day. So one of them at a time is the named release
(docs/install.md, "The named release"). Nothing is built for it and it has no number of its
own: it is a release already on PyPI, with three marks on GitHub. The `stable` branch is at
its commit, its GitHub Release is not marked pre-release, and it is the one marked latest.
The version lines and the bump are as they were.

It moves by rules, with nobody's click. `.github/workflows/stable.yml` runs every Monday at
06:00 UTC, and `.github/scripts/stable_decision.py` applies the rules, which Basile set on
2026-12-18 and `tests/test_stable.py` holds one by one:

1. A release can be named once PyPI has had its source distribution and its wheel for seven
   days, and neither is yanked. Each has passed CI on Ubuntu, Windows and macOS already:
   publish.yml releases nothing else.
2. The branch takes the newest such release above the named one, whose tag is on a commit
   that descends from the branch's, and crosses one minor line at most in a move: from 0.2.x
   it goes no further than the newest 0.3.y, and never to 0.4 while 0.3 has a release not
   yanked, ready or not. A line whose every release is yanked does not count.
3. Nothing moves while an issue labelled `regression` is open, nor while the newest run of CI
   on `main` that has finished did not pass.
4. The branch goes forward only. It is pushed without force, which git refuses for anything
   but a fast-forward.
5. Then the release is marked the latest and not pre-release, with notes GitHub writes from
   the pull requests merged since the named release before it, under a line saying which
   rules it passed. Nobody reads them first. Earlier named releases keep their marks, so from
   0.2.533 on, the releases not marked pre-release are the channel's history.

The order matters to a reader in between: with the branch moved first, a plugin updated in
those minutes is told the release's number by the session-start hook, and PyPI has it. A run
that moved the branch and stopped before the mark is finished by re-running its failed job,
or by the next run, which marks the release at the branch whatever holds a move.

GitHub refuses a move made with a run's own token whenever it brings in a change to a file of
`.github/workflows`, and that token can never be given the right to, so the branch is pushed
with a deploy key of this repository, with write access. Its private half is the secret
`STABLE_DEPLOY_KEY` of the `stable` environment, whose deployment branches are `main` alone.
The key can write any branch here, so the one job that holds it has no right of the token and
runs only git and ssh; the marks are made by another job, with the token.

Nothing runs until the repository variable `MANUSCRIPT_GUARD_STABLE` is `true`, and set to
anything else it holds the branch where it is. Started from the Actions page (**Run
workflow**), the workflow applies the same rules on the day it is started: that is how the
first move is made, and a run started by hand can move the branch on a day that is not a
Monday. A run that cannot read PyPI, GitHub or git moves
nothing and fails, as does one that finds GitHub's latest release past the branch, or the
branch at a commit no release's tag names: `stable` takes no commit of its own, and a pull
request is never opened against it.

A fault in the named release is fixed on `main`, and there is no branch of fixes for an old
release. Label the fault's issue `regression` while it is open: the branch then stays where it
is rather than move to a later release that has the fault too. Once the issue is closed, the
release that holds the fix is named when PyPI has had it for seven days. The rules change only
on Basile's word, in this section, the script and its tests together.

## The template repository

[manuscript-guard-template](https://github.com/BasileChretien/manuscript-guard-template) is
a template repository: its **Use this template** starts a paper's repository with what
`manuscript-guard init --github-actions` writes, pinned to a release. Its files are made
here, and nothing there is edited by hand.

- `tools/template.py` writes them into `template/`, with the version written `X.Y.Z`: the
  files `init` writes as git commits them, a `.pre-commit-config.yaml`, and the README's
  section on starting. `tests/test_template.py` fails while `template/` differs from what it
  writes, so a change to what `init` writes runs `python tools/template.py` and commits the
  result.
- `.github/workflows/template.yml` starts when a run of `publish.yml` has finished. Where
  that run released, it writes `template/` at the release's tag with its number, and pushes
  it, one commit a release; where the files are as they were, it pushes nothing. Started by
  hand on the Actions page, it writes the tag it is given.
- It pushes with a deploy key of the template repository, which can write there and nowhere
  else. Its private half is the secret `TEMPLATE_DEPLOY_KEY` of this repository's
  `template` environment, which only `main` can use, and the job that reads it installs
  nothing. Nothing runs until the repository variable `MANUSCRIPT_GUARD_TEMPLATE` is
  `true`; set to anything else, it stops the pushes.

To make the key, or a new one in its place, the maintainer runs these in an empty folder.
The private half goes from the file to the secret, and the files are then deleted:

```bash
ssh-keygen -t ed25519 -N "" -C manuscript-guard-template -f key
gh repo deploy-key add key.pub --repo BasileChretien/manuscript-guard-template \
  --allow-write --title "manuscript-guard release workflow"
gh secret set TEMPLATE_DEPLOY_KEY --repo BasileChretien/manuscript-guard --env template < key
rm key key.pub
```

An old key is then deleted from the template repository's deploy keys
(`gh repo deploy-key list` and `gh repo deploy-key delete`, with its `--repo`).

## The skills-only edition

Anthropic's plugin directory takes a plugin with command hooks only from an organization it
has verified, and it verifies only a registered business. So the directory is offered
[manuscript-guard-skills](https://github.com/BasileChretien/manuscript-guard-skills): the
skills of `plugin/skills` without the hooks, in a repository of its own, written at each
release. Nothing there is edited by hand, and nothing of it is kept here.

- `tools/skills_edition.py` writes it into an empty folder: the skills byte for byte, a
  manifest named `manuscript-guard-skills` at the plugin's version, a marketplace that lists
  it alone, the plugin's icon, `LICENSE`, a README that takes "The skills" and "What sends
  data" from `plugin/README.md`, and a `PRIVACY.md` that takes "What sends data" too, which
  the manifest names as its privacy policy for the directory. `tests/test_skills_edition.py` holds what it writes,
  and CI's plugin-manifests job validates it, with the directory's own checks where Claude
  Code has them.
- Its skills are the plugin's, so a skill that says what a hook does says it of where the
  hooks run, as "Where the hooks run, they ask the person". The same file's
  `test_a_skill_says_what_a_hook_does_only_of_where_the_hooks_run` finds a sentence that
  says a hook acts and not that.
- The directory refuses a new plugin with more than 500 KiB of text, and a skill that gives a
  command fetching code. The same file holds both: `plugin/skills` stays under the first, and
  what to install is said in the README. A skill at the limit loses what an agent would get
  right without it, never a rule.
- `.github/workflows/skills-edition.yml` starts and pushes as `template.yml` does, one
  commit a release, with a deploy key of the edition's repository: the secret
  `SKILLS_EDITION_DEPLOY_KEY` of this repository's `skills-edition` environment, which only
  `main` can use. Nothing runs until the repository variable
  `MANUSCRIPT_GUARD_SKILLS_EDITION` is `true`.

To set it up, the maintainer makes the repository and the environment, then the key, in an
empty folder: the private half goes from the file to the secret, and the files are then
deleted. A new key in place of an old one is the second group alone.

```bash
gh repo create BasileChretien/manuscript-guard-skills --public \
  --description "The skills of manuscript-guard, without its hooks"
gh api -X PUT repos/BasileChretien/manuscript-guard/environments/skills-edition \
  -F "deployment_branch_policy[protected_branches]=false" \
  -F "deployment_branch_policy[custom_branch_policies]=true"
gh api -X POST repos/BasileChretien/manuscript-guard/environments/skills-edition/deployment-branch-policies \
  -f name=main -f type=branch

ssh-keygen -t ed25519 -N "" -C manuscript-guard-skills -f key
gh repo deploy-key add key.pub --repo BasileChretien/manuscript-guard-skills \
  --allow-write --title "manuscript-guard release workflow"
gh secret set SKILLS_EDITION_DEPLOY_KEY --repo BasileChretien/manuscript-guard --env skills-edition < key
rm key key.pub
```

Then the variable, and a first run by hand with the newest release's tag:

```bash
gh variable set MANUSCRIPT_GUARD_SKILLS_EDITION --repo BasileChretien/manuscript-guard --body true
gh workflow run skills-edition.yml --repo BasileChretien/manuscript-guard -f tag=v<number>
```

The directory is given that repository, its default branch and no path, at
https://claude.ai/directory/manage. Each release raises the edition's version, as the
directory asks.

## Running it

```bash
pip install -e ".[dev]"
pytest -q
ruff check src tests
```

The R interoperability tests skip when R is absent, and the Zotero tests skip when Zotero
is not running. Neither is required to work on the rest.

To run it faster, as CI does, run the suite on parallel workers and then the tests that
read a clock, which a worker beside them would slow:

```bash
pytest -q -n auto -m "not timing"
pytest -q -m timing
```

CI runs the suite on each system in parts, side by side: four on Ubuntu and Windows, two on
macOS, of which the account may run five jobs at once. `--part 2/4`, after either command,
runs the second of four: a test's part comes from its name, and the four together are every
test once (`tests/test_parts.py`). So a test may not read what another test left behind: the
two may stand in different parts.

A pull request runs macOS with Python 3.13 alone, and `main` with 3.10 too. What fails there and
nowhere else is seen after the merge: nothing is released until `main` passes, so put it right
first.
