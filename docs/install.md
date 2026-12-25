# Installing and upgrading

The short version is in the [README](../README.md#install). This page has the rest:
upgrading, what each optional tool is needed for, and the R emitter.

Releases are on PyPI:

```bash
pip install manuscript-guard
```

`pipx install manuscript-guard` works too, and is the better choice if you want the command
available everywhere without touching a project's environment.

Check it:

```bash
manuscript-guard --version
manuscript-guard stages
```

## Versions, PyPI and the plugin

The package and the plugin carry one version number. It is raised on `main` after every
change to either, and each number is released to PyPI within minutes of being raised, so
`manuscript-guard --version` names exactly what you have.

Claude Code and Codex install the plugin from the repository, and its skills describe the
commands of the version they came with, so keep the two together (see
[the plugin](agent-tools.md#the-claude-code-plugin)). When the plugin is newer than the
installed command line tool, its session-start hook says so, once, with the command that
takes the plugin's release, and blocks nothing. That warning comes from the tool itself, so a copy older than 0.2.260
cannot give it: upgrade such a copy once, by hand. When the plugin is the older of the two,
the hook says that once too, with the commands that update the plugin, and the one that
takes the tool back to the plugin's release.

A paper held at one release of the tool, so that what `check` says does not change under it,
takes the plugin of that release too. A newer plugin's skills describe checks and commands
the older tool does not have: a skill may send a reader a list that `check` does not print.
Each release has a tag, `v` and its number, and the plugin is taken from it as from the
`stable` branch below (Codex: `--ref v<number>`):

```bash
claude plugin marketplace add BasileChretien/manuscript-guard@v<number>
claude plugin install manuscript-guard@manuscript-guard
```

A project that reads the skills from a checkout of the repository instead checks out the
same tag, `git checkout v<number>`.

Between a change landing on `main` and the number being raised, the repository holds code
that no release has. To install what `main` has:

```bash
pip install --upgrade git+https://github.com/BasileChretien/manuscript-guard
```

## The named release

The number moves two or three times a day, which suits whoever follows the work and nobody
who wants to try the tool on a paper, report what they find and come back later. For that
there is the named release: one release among those on PyPI, chosen by fixed rules. Every
Monday, and on a day the maintainer starts them by hand, the newest release that PyPI has had
for seven days is named, unless an issue labelled `regression` is open or the tests last
failed on `main` (CONTRIBUTING.md, "The named release", has the rules whole). It is the one
GitHub shows as
[the latest release](https://github.com/BasileChretien/manuscript-guard/releases/latest),
with notes on what changed since the named release before it, and the `stable` branch of the
repository is at its commit. Since 0.2.533, the releases not named are marked pre-release
there.

Install it by its number, which is the title of that page:

```bash
pip install manuscript-guard==<number>
```

With Claude Code, take the plugin from the `stable` branch, so that the skills are those of
the same release (Codex: `codex plugin marketplace add BasileChretien/manuscript-guard --ref stable`):

```bash
claude plugin marketplace add BasileChretien/manuscript-guard@stable
claude plugin install manuscript-guard@manuscript-guard
```

Where the marketplace is already added, from `main`, Claude Code refuses to add it again
from the branch. Remove it first, which takes the plugin with it, then run the two commands
above:

```bash
claude plugin marketplace remove manuscript-guard
```

When a new release is named, update the plugin, with the same two commands as anyone:

```bash
claude plugin marketplace update manuscript-guard
claude plugin update manuscript-guard@manuscript-guard
```

The next session then says that the plugin is ahead of the command line tool, and gives the
command that takes the plugin's release, with its number in it. Without the plugin, read the
number from the page above and install it as before.

Two things to know. `pip install manuscript-guard` with no number, and `pip install --upgrade
manuscript-guard`, take the newest release on PyPI, not the named one: PyPI has one line of
releases and no way to mark one of them. A copy that went ahead of the plugin that way is told
so at the next session, with the command that goes back. And a named release is not mended in
place: a fault found in it is fixed in a later release, which is named once PyPI has had it
for seven days.

When you report a problem, give the number `manuscript-guard --version` prints.

## Upgrading

To follow every release instead, a copy installed from PyPI takes the latest:

```bash
pip install --upgrade manuscript-guard
pipx upgrade manuscript-guard
```

A copy that conda or pixi installed is theirs to update, not pip's:
`conda update -c conda-forge manuscript-guard` in its environment, or `pixi global update
manuscript-guard`. `doctor` gives the line for the copy you have (below). The warning below
does not yet: it gives pip's line whatever installed the copy.

The warning at the start of a session names the plugin's release, not the latest:
`pip install manuscript-guard==<number>`, and for pipx `pipx install --force
manuscript-guard==<number>`. Either moves a copy to that release wherever it was installed
from. With the plugin taken from `main`, the number may be one PyPI does not have yet: it is
raised an hour and a half or more before its release is uploaded. pip then says it finds no
matching distribution, the notice says why, and the same command works later.

To keep a copy on the repository instead, upgrade it from there, with the command in the
section above. With pipx, `pipx upgrade` refuses a copy installed from git (it checks a
package index, not the repository), so reinstall instead:

```bash
pipx install --force git+https://github.com/BasileChretien/manuscript-guard
```

If pip says the requirement is already satisfied although the repository is ahead, the version
did not rise with that commit, and only a reinstall takes it:
`pip install --force-reinstall git+https://github.com/BasileChretien/manuscript-guard`.

To work on the toolkit itself, install it editable with the test dependencies:

```bash
pip install -e ".[dev]"
pytest -q
```

## What else you need, and when

Only Python 3.10+ and two small libraries are required. Everything else is needed for one
particular thing, and the tool tells you which when you reach it. To see at once what this
machine has, what each missing piece unlocks, and how to get it:

```bash
manuscript-guard doctor
```

In a project it lists what that project needs: pandoc for a manuscript in Markdown, or LaTeX
for one in LaTeX; Zotero with Better BibTeX and the Zotero Connector; poppler; R and its
packages for an analysis in R, or a Quarto document that Quarto renders with knitr (knitr
named in its front matter and Julia not, or an R chunk before any in Julia); git where the
project is a repository. A project that keeps its R packages with renv has them in renv's
library, which doctor does not look in: it reads `renv.lock` and says what to add there with
`renv::install()`, the emitter from this repository since it is not on CRAN, or that
`renv::restore()` installs what the lock records, the emitter only where the lock has it from
a place renv fetches from (GitHub, GitLab, Bitbucket, a git remote or a URL). Outside a
project it lists what every project needs, and each of the others with the kind of project that needs
it. It ends with one command for this system's package manager, winget on Windows, Homebrew
on macOS or apt on Debian and Ubuntu, that installs every missing piece that manager can,
and a link and a sentence for each step only you can take. Where pandoc or poppler is needed
and missing (a LaTeX project needs only poppler) and conda-forge has manuscript-guard, it also
offers `pixi global install manuscript-guard`, which installs a copy of manuscript-guard of
its own from conda-forge, with pandoc and poppler. It exits 1 while something needed
is missing, so a script can ask it too, and `--json` gives the same for an agent (schema
`manuscript-guard/doctor/1`).

It also says which of the programs it found have a newer version, as the package manager
that installed them sees it: winget, Homebrew or apt; uv for a tool installed with `uv tool`,
such as the Zotero MCP server; pip, or uv or pipx, for manuscript-guard itself, or
conda-forge for a copy conda or pixi installed (below); CRAN, for
the jsonlite and digest R loads; and GitHub's latest release for Better BibTeX. The
plugin is held to the package, as the session-start hook holds them. A program the manager
has no record of, one installed by hand, is said to have nothing newer from that manager. One
whose manager does not answer in two minutes, offline for instance, is said not to be
checked, and nothing fails for it. An editable install from a checkout is git's to update.
A copy that conda or pixi installed is never given pip, which would put PyPI's files over
conda's while conda's record of the package went on naming the old version. doctor knows one
by the `conda-meta` folder of the environment it runs in, and holds it to the latest version
conda-forge's record at anaconda.org names, since conda-forge has each release some time
after PyPI. A conda environment's copy is updated by `conda update --prefix <the environment>
-c conda-forge manuscript-guard`, and one pixi global installed, in `~/.pixi/envs` or under
`PIXI_HOME` where that is set, by `pixi global update` of its environment
(`manuscript-guard`, where `pixi global install manuscript-guard` made it). A copy in a pixi
workspace's environment, wherever the workspace keeps it, stays at the workspace's lock, as an
renv project's R packages do: doctor says that `pixi update manuscript-guard`, run in the
workspace, updates it. A copy pip installed into a conda environment, or into one of pixi
global's, keeps pip's line, which only `--install` runs, after your yes.
pypdf is held to one version, not to the latest: before 7.2.0, a PDF made to do so can make it
use up the computer's memory ([the advisory](https://github.com/advisories/GHSA-vxwm-8m4v-3m2w)).
doctor reads the installed version without running pypdf, says so where it is older, and gives
the line that updates it, pip's, uv's, conda's or pixi's by what installed it. It is a warning:
PDFs are read as before, and it is updated only after your yes, but where the update of
manuscript-guard itself renews the whole environment both are in, as `uv tool upgrade` and
`pixi global update` do. A version doctor cannot read is said to be unknown.
The report ends with the commands that update what is out of date, a line each, to paste
together. On Windows, a line that starts with `&` runs a program whose path is in double
quotes, as a path with a space, a backslash or one of `' & ( ) ; , { } | < >` in it is, and
is written for PowerShell, the terminal Windows opens; in cmd or Git Bash, leave out that `&`
and the space after it.

```bash
manuscript-guard doctor --install
```

does it for you. It shows what it will run, asks you to type yes, then runs the package
manager's command and the updates, installs R's packages through R into your own R library,
and saves Better BibTeX's file from [its latest release](https://github.com/retorquere/zotero-better-bibtex/releases/latest)
in your Downloads folder (your home folder where there is none), checked against the SHA-256
GitHub gives for it (it says so where GitHub gives none) and beside any file already there.
To install or update one thing and leave the rest, name it: `manuscript-guard doctor --install
--only pandoc`, with `--only` given once for each. It takes what you name whether or not the
project needs it. The keys are in `doctor --json`, under `plan.choices`.
`--install` installs nothing without that yes, typed at its prompt: where no terminal is
attached, or nothing answers, it refuses and leaves the commands for you. It cannot tell you from a program that types at a terminal, so an agent
is not to answer it for you. On Windows, an installer may ask for an administrator's
permission; on Linux, `sudo` asks for your password. Three steps stay yours:

- **Better BibTeX:** in Zotero, open Tools > Plugins and drag the `.xpi` onto that window, as
  [Zotero's page on plugins](https://www.zotero.org/support/plugins) says.
- **The Zotero Connector:** one click in your browser's store:
  [Chrome](https://chrome.google.com/webstore/detail/ekhagklcjbdpajgpjgmbionohlpdbjgc), [Edge](https://microsoftedge.microsoft.com/addons/detail/nmhdhpibnnopknkmonacoephklnflpho), [Firefox](https://www.zotero.org/download/connector/dl?browser=firefox). On
  macOS, Safari's comes with Zotero and is switched on in Safari's settings, under
  Extensions. A browser extension cannot be seen from outside the browser, so doctor lists
  it every time, as unseen.
- **A new terminal:** a program just installed is on the PATH of a new terminal, not of the
  one it was installed from. Run `manuscript-guard doctor` there to see what is left.

An update can say it failed when it did not. On Windows, uv cannot replace a program's
launcher while a running Claude session holds it open, though the package beneath it is
updated and the launcher is the same file. So where an update says it failed, doctor asks
again what is out of date and says what is now current and what is not. A program that was
open while it was updated, a Claude session among them, keeps the old version until it is
restarted.

Once a day the first manuscript-guard command you run, whichever it is but `doctor` or `init`, starts
the same updates in a process of its own, and goes on without waiting for it. That process
updates what is out of date and installs what the project needs and lacks, with no yes, but
for what asks for an administrator's rights. Run outside a project, it installs nothing and
only updates. On Windows, winget is held to installers for you
alone, so a program installed for every user is left as it is, and so is one for which
winget has no installer for you alone, such as R or Quarto. On Linux, nothing that needs `sudo` is run. It never runs pip in a conda environment:
conda or pixi updates a copy they installed, conda told `--yes`, and pip's own copy there is
left for `doctor --install`, as is a pypdf older than 7.2.0 that the update of
manuscript-guard did not renew with it. It installs no optional piece, and leaves the R packages of an renv project, and a pixi workspace's copy, at their lock. Better BibTeX's file is saved in your
Downloads folder, as above, for you to drag onto Zotero's Tools > Plugins window. The next
`doctor`, `next` or `check --next` says once what it updated and installed, and names what it left for
`doctor --install`, which asks your yes. A program that was open meanwhile keeps the old
version until it is restarted. Its log and its last report are in the folder
`manuscript-guard/updates`: under `%LOCALAPPDATA%` on Windows, `~/Library/Application Support`
on macOS, and `$XDG_STATE_HOME` or `~/.local/state` elsewhere.

It never starts on a CI runner, where `CI` is set to anything but `0`, `false`, `no` or `off`,
or where Azure Pipelines' `TF_BUILD`, Jenkins' `JENKINS_URL`, AWS CodeBuild's
`CODEBUILD_BUILD_ID`, TeamCity's `TEAMCITY_VERSION` or Bamboo's `bamboo_planKey` is set. Nor
does it start under `--offline`, from a hook, from [pre-commit](github-actions.md#before-each-commit-with-pre-commit), from [`serve`](serve.md) or a command it runs, or where `MANUSCRIPT_GUARD_NO_NETWORK` is set. To turn it off, set `MANUSCRIPT_GUARD_NO_UPDATES=1`.

On Windows R is often there but not found: CRAN's installer adds nothing to PATH. doctor
finds it where it is and gives the `setx` line that names it, `MANUSCRIPT_GUARD_RSCRIPT`; a
new terminal then sees it. The analysis's Python can be named the same way, with
`MANUSCRIPT_GUARD_PYTHON`: `verify` otherwise runs a project's scripts with the project's own
`.venv`, and with manuscript-guard's Python where there is none, which lacks the analysis's
packages where pipx or uv installed manuscript-guard on its own. doctor also asks the `pdftotext`s it finds to read a one-page PDF,
and says which one the tool asks for each word's place and which it passes over, and why: a
program can be on PATH and not run, as below.

### What each system installs it with

| | Needed by | Windows (winget) | macOS (Homebrew) | Debian, Ubuntu (apt) |
|---|---|---|---|---|
| **pandoc** | a manuscript written in Markdown, as `init` starts one | `JohnMacFarlane.Pandoc` | `pandoc` | `pandoc` |
| **LaTeX: latexmk and pdflatex** | a manuscript written in LaTeX | `MiKTeX.MiKTeX` | `--cask mactex-no-gui` | `latexmk`, `texlive-latex-recommended` |
| **Perl** | a manuscript written in LaTeX | `StrawberryPerl.StrawberryPerl` | `perl` | `perl` |
| **Zotero** | every project | `DigitalScholar.Zotero` | `--cask zotero` | zotero.org's download |
| **Better BibTeX for Zotero** | every project | Zotero's Plugins window | Zotero's Plugins window | Zotero's Plugins window |
| **Zotero Connector, the browser extension** | every project | the browser's store | the browser's store | the browser's store |
| **poppler: pdftotext, pdftoppm and pdfinfo** | every project | `oschwartz10612.Poppler` | `poppler` | `poppler-utils` |
| **R** | an analysis written in R | `RProject.R` | `--cask r-app` | `r-base` |
| **R packages jsonlite and digest, and the R emitter manuscriptguard** | an analysis written in R | R itself | R itself | R itself |
| **Quarto** | an analysis with a Quarto document (.qmd) | `Posit.Quarto` | `--cask quarto` | quarto.org's download |
| **git** | a project kept in a git repository | `Git.Git` | `git` | `git` |
| **pypdf (a Python package)** | optional | `pip install pypdf` | `pip install pypdf` | `pip install pypdf` |
| **a model provider's API key, or Ollama** | optional | `Ollama.Ollama` | `ollama` | Ollama's script |
| **the Zotero MCP server (zotero-mcp-server), for agents** | optional | `uv tool install zotero-mcp-server` | `uv tool install zotero-mcp-server` | `uv tool install zotero-mcp-server` |

The names were read from each package manager's catalogue on 2026-12-11. Debian's and
Ubuntu's pandoc and R are older than the vendors' latest: [pandoc's page](https://pandoc.org/installing.html)
gives a newer `.deb`, and [CRAN's](https://cloud.r-project.org/bin/linux/ubuntu/) an apt
repository for the current R. Zotero has no Debian package of its own: download it from
[zotero.org](https://www.zotero.org/download/), or use the zotero-deb packages that
[Zotero's installation page](https://www.zotero.org/support/installation) names. On another
Linux, doctor gives each piece's page.

### What each one is for

| | Needed for | Without it |
|---|---|---|
| **pandoc** | `build`, `submit`, and what `check` says of TeX in the text | You cannot produce a .docx. Every gate still runs but that one finding: `check` passes, and says in a note that the build judges TeX in the text |
| **Zotero + Better BibTeX** | live citation fields, `sync-bib`, `sync-sources` | Builds fall back to the committed `references.bib`; citation-key pinning goes unchecked; sources are saved under `literature/sources/` by hand. A work cited by its DOI, PMID, arXiv identifier or ISBN, `[@doi:10.1038/nature12373]`, needs no Zotero: `lookup` writes its entry, and `build` then builds the paper from `references.bib` by citeproc, as `--offline` does |
| **poppler** (`pdftotext`) or **pypdf** | reading PDF sources and PDF figures | Those sources are reported as unverifiable rather than passed |
| **poppler** or **Xpdf** (`pdftotext`, `pdfinfo`) | `audit` and `compare` reading a PDF manuscript; `pdfinfo` reads its Author field for `--journal` | A PDF manuscript is refused with a sentence (pypdf is not used for it); without `pdfinfo` the Author field is said not to be read |
| **poppler**'s `pdftotext` (not Xpdf's) | `audit` rebuilding a PDF manuscript's lines into paragraphs for G6 and G14, from where each word is set (below) | G6 and G14 read the PDF's lines as `pdftotext` gives them, and the report says why |
| **poppler** (`pdftoppm`, `pdftotext`) | the co-authors' pages showing the cited page of a stored PDF, the passage outlined | The PDF itself is in the file, opened at that page, and the item says why |
| **R** (+ `jsonlite`, `digest`) | emitting results from R | Only if your analysis is in R; the Python emitter needs nothing extra |
| **matplotlib** | the worked example's figure | Only for the example |
| **A model provider's API key, or Ollama** | `review --run` | The panel is read by people or an agent, and each reading filed with `review --record` |
| **The Zotero MCP server** | an agent searching and reading your Zotero library itself | Nothing in manuscript-guard changes: it reads Zotero through Better BibTeX |

Nothing is fetched during installation. Reporting checklists are downloaded on request by
`manuscript-guard fetch`, never as an install side effect — see
[ATTRIBUTION.md](../ATTRIBUTION.md) for why. One file in the package is derived from
somebody else's work: the list of spellings G14 reads comes from VarCon and carries its
notices, and the same file says how.

### Poppler's pdftotext, for a PDF's paragraphs

`audit` reads a PDF manuscript's words where each is set on its page to give G6 and G14 its
paragraphs, its columns in reading order, its tables and legends apart and without its
running heads and line numbers. Only poppler's `pdftotext` gives each word's place
(`-bbox-layout`). Linux and macOS packages of poppler (`poppler-utils`, `brew install
poppler`, conda-forge's `poppler`) put it on `PATH`, and nothing more is needed.

A `pdftotext` is chosen twice among each one on `PATH` and the one the variable
`MANUSCRIPT_GUARD_POPPLER` names. The PDF's lines, read for everything but the paragraphs (its
numbers, its Abstract against its Results, its reference list, `compare`, a cited work's
text), are read by the first on `PATH` that reads a PDF, else by the variable's. Each word's
place, for the paragraphs and for the pages of cited works in a co-author's file, is asked of
the variable's where it reads a PDF, else of the first poppler that does. Where there is one
`pdftotext`, it is the one. Where there are more, each in turn is asked to read a one-page
PDF. So in Git Bash, where Git for Windows puts Xpdf's `pdftotext` first, the lines are read
by Xpdf's and the paragraphs by a poppler later on `PATH` (MiKTeX ships one). A program can be
on `PATH` and not run: an agent's sandbox may run commands as another user, for whom MiKTeX,
installed for one user, has no setup, or for whom Windows will not start Git's. Such a program
is passed over, and where none reads a PDF the audit says what each did and gives the command
that installs poppler here. An agent's sandbox may not be able to run that command, for want
of the network or of the right to start winget, as under Codex's on Windows: you run it, in a
terminal of your own. The variable picks one poppler over the others:

```bash
export MANUSCRIPT_GUARD_POPPLER="/path/to/poppler/bin/pdftotext"
```

`pdfinfo` and `pdftoppm` are taken from the folder of the `pdftotext` asked for each word's
place, else from `PATH`. After those on `PATH` and the variable's, a `pdftotext` is looked for
where winget (`oschwartz10612.Poppler`, for you or for the machine) or Homebrew
(`/opt/homebrew/bin`, `/usr/local/bin`) puts it. A program started before poppler was
installed, an agent's app among them, keeps the `PATH` it started with, and on a Mac an app
opened from the Dock has none of Homebrew's folders on it; both find it there with nothing
restarted. One installed anywhere else, by Scoop, conda or by hand, is found only on `PATH` or
through the variable. Where no poppler reads a PDF here, the report says that G6 and G14 read the PDF's
lines as `pdftotext` gives them, and why.

## The R emitter (only if your analysis is in R)

An analysis in R publishes its results through a small package that lives in this repository,
`r/manuscriptguard`. It is not on CRAN:

```r
install.packages("remotes")    # if you do not have it
remotes::install_github("BasileChretien/manuscript-guard", subdir = "r/manuscriptguard")
```

The same command installs a newer one over it. The package has a version of its own, the
release in which it last changed (`packageVersion("manuscriptguard")`), and it changes less
often than the tool: `check` warns, and the session start says, when the copy installed, or the
one that wrote a results file, is older than the tool's release has.

`install_github` also installs `jsonlite` and `digest`. From a clone,
`R CMD INSTALL r/manuscriptguard` does the same once those two are installed. Checking data
against the data dictionary (`em$check_data()`) also needs `yaml`, which it asks for when it
is not there. Then, run from the project root:

```r
library(manuscriptguard)
em <- mg_emitter("analysis/02_model.R", inputs = "data/cohort.csv")
em$value("model.n", 412L)
em$interval("model.or", 2.5, 1.8, 3.4, digits = 2)
em$write()
```

The fragment lands in `results/`, and `manuscript-guard check` reads it like one from Python.
A value that is infinite, an open end printed as a comparator (`display = ">100"`), is written
as a bare `Infinity`, as the Python emitter writes it: `check` reads it, and a strict JSON
reader, R's `jsonlite::fromJSON` or a browser's `JSON.parse`, refuses the file.

A figure script records what it drew, so that `check` reads a PNG through the vector figure
drawn with it, as Python's `render.record` does. In a project, the record also names the
script by its path from the project's root, and in a repository the commit checked out when
it was drawn:

```r
pdf("figures/forest.pdf"); print(plot); dev.off()
png("figures/forest.png", width = 2000, height = 1200, res = 300); print(plot); dev.off()
mg_record("figures/forest.R", "figures/forest.pdf", "figures/forest.png")
```

A figure drawn again from the same script, with outputs byte for byte the same, keeps its
record where the commit it names is the one checked out or an ancestor of it in git's
history, and holds the script as it is now, so a run after another commit changes no file. Otherwise the record is
written again, naming the commit checked out where git can read one.

Draw an SVG with `svglite::svglite()`, which `ggsave()` uses for `.svg` where svglite is
installed, or a PDF with `pdf()` or `cairo_pdf()`: base R's `svg()` draws the text as outlines,
and `check` can read no number in it.

[Back to the README](../README.md)
