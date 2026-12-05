# A paper's repository runs the check in GitHub Actions

`init --github-actions` writes `.github/workflows/manuscript-guard.yml` at the root of the
git repository the project is in, since GitHub reads a workflow there only, with the
project's folder as the action's `path`. Where a `paper.yaml` is, it writes that file alone.
Basile chose on 2026-11-05, among four ways, a composite action at this repository's root
(`action.yml`) and a short caller of it: the caller holds what is the author's (the triggers,
the runner, steps of their own before the action, which a reusable workflow would not let
them add), and the action the rest, so a fix reaches a paper when its pin moves. The caller
names the action at the installed version, the only pin `init` can know; the action installs
the tool from its own files, so the code is the pinned ref's, a tag or a commit.

The job runs `verify` only when asked (an analysis needs its environment and its inputs, and
restricted ones are not in a checkout), and before `check`, which reads the run it records.
It runs `check --json`, which says the stage it held the manuscript to and the lines on what
no gate decides, so the report kept says both; never the tool's version, which the `check`
reading of `tests/readings.py` would find changed at every release. It builds only where
check passed, so no artefact holds a document of a manuscript that fails at its stage (the
Word supplement of `build --skip-checks` is not named UNCHECKED). The artefact is a folder of
the runner's holding the report and the documents, and nothing else of the project: not what
`verify` printed, which quotes a failing script and so may hold its data (round 1). It is read
by those who can read the repository, so it reaches no one new. The action finds the
manuscript and the build folder where `paths:` puts them (`ci_report folders`), and the job
summary shows each message in a code span, so that a contributor's sentence is never a link,
and at most 200 findings of each kind, each message, place and line of what was recorded
clipped, within a budget of bytes, so that it stays under GitHub's 1 MiB (rounds 1 and 2). The
workflow reads only: `contents: read`, no secret, `persist-credentials: false` so no token is
left in the checkout while `verify` runs the project's code, `pull_request` and never
`pull_request_target`.

The badge says "manuscript-guard check | passes at stage drafting", "fails at stage
drafting" or "did not run", and nothing else: no count and no word that claims more than a
pass at a stage. Blue for a pass at every stage, not green, since a pass at `design` holds
almost nothing. It is off until a repository variable turns it on; then a job of its own,
the only one that may write, checks nothing out and runs nothing of the project, writes
shields.io's description of it from the check job's outputs, after holding the stage to the
five and `ok` to true or false (`ci_report.badge`), and force-pushes it as the one commit of
a branch. A weekly job of reference currency, which will need a provider's key, is left to
the change that adds `references --run`: a workflow of its own, on a schedule only, the key
given to its one step.

`tests/test_github_action.py` holds the actions to this: no expression written into a
script, pandoc's default the version CI pins, TeX Live the `latex` job's, a third party's
action pinned to a commit, no secret, the order of the steps, what is uploaded, and the
badge job alone writing. CI's `github-action` job runs the action on the worked example, and
on a copy with a number typed over a binding, which fails and builds nothing.
