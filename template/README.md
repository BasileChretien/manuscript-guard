# Untitled manuscript

Checked by [manuscript-guard](https://github.com/BasileChretien/manuscript-guard).

    manuscript-guard check

Numbers in `manuscript/` are bindings into `results/` (written by the analysis) and
`literature/` (extracted from sources). Nothing is typed by hand, so nothing goes stale.

## Starting from the template

This repository began as a copy of
[manuscript-guard-template](https://github.com/BasileChretien/manuscript-guard-template),
which holds the files `manuscript-guard init --github-actions` writes for a new paper, at
manuscript-guard X.Y.Z. To start a paper of your own from it, press **Use this
template** on that page. Choose **Private** for a paper that is not public yet: the
repository will hold the analysis and the drafts.

Then, on your computer:

1. Install manuscript-guard, with Python 3.10 or later, and clone the new repository:

   ```bash
   pip install manuscript-guard
   git clone https://github.com/<you>/<your-paper>
   cd <your-paper>
   ```

2. Give the paper its title. With an agent tool that has the manuscript-guard plugin, such
   as Claude Code or Codex, tell it to use manuscript-guard for this paper: it asks you each
   decision the project needs, the title first, and writes your answers in. Without one, put
   the title in `paper.yaml` and in the header of `manuscript/main.md`.
3. Run `manuscript-guard next`. It says what to do first, and the command that does it.
4. To have git run `manuscript-guard check` before each commit, install
   [pre-commit](https://pre-commit.com) and run `pre-commit install` once here.

Then put the paper's title in the first line of this file, and replace this section with a
few lines about the paper.

On each push to `main` and each pull request, GitHub runs `check` and builds the documents
(`.github/workflows/manuscript-guard.yml`). That file and `.pre-commit-config.yaml` name
manuscript-guard X.Y.Z. What the workflow does, and how to move both to a later
release:
[Checking a paper in GitHub Actions](https://github.com/BasileChretien/manuscript-guard/blob/main/docs/github-actions.md).

New to keeping a paper in code?
[Getting started](https://github.com/BasileChretien/manuscript-guard/blob/main/docs/getting-started.md) says what you need and what
to do in your first hour.
