# Depositing the code and the results

`manuscript-guard package` writes `build/package/<name>/` and a `.zip` of it: the analysis
scripts, the results and their digests, the figure scripts and figures, the plan, the
literature ledger, the lockfiles and the licence, with a README on running it again,
`CITATION.cff`, `BOUND.md` (each result the paper prints, and where) and `INPUTS.md` (every
input the analysis read, and how to obtain the ones that are not there). An input goes in
only when the analysis declared it synthetic or `paper.yaml` lists it in `package.share`; one
declared restricted never does. The tool uploads nothing: depositing is yours.

```bash
manuscript-guard package --dry-run      # what would go in and what would be left out
manuscript-guard package                # the folder and the .zip
manuscript-guard package --ro-crate     # with the files below
manuscript-guard package --companion    # and a page to read it by (needs pandoc)
manuscript-guard verify --package build/package/<name>.zip   # run it from the package alone
```

## What only you can say of it

Four things about a deposit are the authors' to say, and `paper.yaml` holds them under `package:`.
`manuscript-guard set` writes each, and leaves every comment and every other line as it was:

```bash
manuscript-guard set package.licence MIT CC-BY-4.0        # or one alone
manuscript-guard set package.share data/event_terms.txt   # every input that may go, or none
manuscript-guard set package.request "Apply to the registry's data committee, in writing."
manuscript-guard set package.doi https://doi.org/10.5281/zenodo.1234567
```

- `package.licence` is the licence, or both where the code and the data are under two, by its
  identifier on the [SPDX License List](https://spdx.org/licenses/). An identifier that is not
  there is refused; one of your own is named `LicenseRef-` and a name. The licence's text is a file
  of the project, `LICENSE`, which the tool does not write.
- `package.share` lists each input that may be deposited, by its path as the analysis names it. It
  is the whole list each time. An input that no analysis declares is refused, and so is one declared
  restricted, under any name the same file has: no list lets it go. While a results file cannot be
  read, no input is added, since that file may declare it restricted. One declared synthetic goes
  without being listed.
- `package.request` says how someone obtains the inputs left out: who to apply to, on what terms.
- `package.doi` is the DOI your repository reserved or gave, alone or as its link. A test DOI is
  refused.

`package --dry-run` lists each input with the reason it goes or stays. Where an agent runs `set` for
you, the hooks put to you a licence it declares, an input it adds and a DOI it writes. Taking an input
out of the list, and saying how to ask, they do not, unless they cannot read the command exactly: a
path between quotation marks, or a sentence that holds a word they look for, such as `stage`.

## Code the scripts load from elsewhere

A script that imports or sources a file outside `analysis/` and `figures/`, `lib/helpers.py`
or `R/clean.R`, needs it in the package. `package` reads each script it packages, and each
script a results file names as the one that wrote it, and takes what they load where git
tracks it (outside a repository, as it is on the disk), at the same path, with the script
that loads it as the reason; then what that file loads, and so on. The README lists its
folder as "code the scripts load". What it reads, without running anything:

- in Python, each `import` and `from ... import`, a function's body included, looked for in
  the script's folder, in each folder the code adds to `sys.path`, and at the project's root
  and in its `src/`; each file run or imported by its path (`runpy.run_path`,
  `spec_from_file_location`, `exec(open(...).read())`);
- in R, `source()` and `sys.source()`, `reticulate::source_python()` and `py_run_file()`,
  `knitr::read_chunk()` and `knit_child()`, `Rcpp::sourceCpp()`, a local module of
  `box::use()`, `targets::tar_source()`, `devtools::load_all()`, `library()` of the R package
  the project itself is (its DESCRIPTION, NAMESPACE, R files and some of its sources, not all
  that `load_all()` reads: DESIGN.md's Known gaps say which), and the files a `lapply()` or a
  `for` hands to `source`, where they are written out or are the files of one folder
  (`list.files("R")`). A path is looked for
  from the project's root, where `verify` runs a script, then from the script's folder; in an
  R Markdown or Quarto file the other way round.

A path is worked out from literals, `__file__`, `pathlib`, `os.path`, `file.path()`,
`here::here()` and `paste0()`, and from a name the code gives one such value and no other.

| Code | Says |
|---|---|
| `package-code-left-out` | A file a script loads that the package leaves out: one git does not track, a link, a file of the manuscript's folder without `--with-manuscript`. It refuses the package. Commit the file or move it beside the scripts; where it may not be shared, declare it an input of the script and say in `package.request` how to obtain it. An import the code can do without (in a `try` that takes the `ImportError`, under `if TYPE_CHECKING`) and the files of a folder a script sources by `list.files()` only warn. |
| `package-code-withheld` | A file a script loads that is a declared input the package withholds: INPUTS.md names it and how to obtain it, and `verify --package` does not run the script. A note. |
| `package-code-outside` | Code outside the project, or named by an absolute path only this computer has. A warning: the package does not hold it. |
| `package-code-unread` | A path the code computes, a file named that is not where it is looked for, or an import found in no folder looked in where a file of the project the package leaves out has its name. A note: whether the package holds what the script loads is not known, and the run below decides. |

## Running the package alone

`verify` copies the whole project, so it cannot see what the package leaves out.
`manuscript-guard verify --package PKG` takes the `.zip` or the folder `package` or `deposit`
wrote, opens it as `audit --package` does, refuses it where that reading finds
`package-manifest-invalid`, `package-file-missing` or `package-file-changed` (a manifest it
cannot read, or a listed file missing, for instance), copies it to a
folder outside any project and runs there what `verify` runs, comparing each results file
with the one packaged. What else `audit --package` finds does not stop the run: a file the
records do not name, for instance, is run with the rest. It takes `--only`, `--rscript`,
`--python` and `--timeout` as `verify` does, but starts no script with a Python the package holds,
its `.venv`'s or another: name one of yours, by its whole path, that has the packages its scripts
import.

A script that declared an input the package withholds is not run, and is said not to have
been, with the input and why: nothing is wrong with it, and it cannot run. Its results stay
in the copy for a script that reads them. Every withheld input is named first, with the
scripts that read it. Where no script could run, nothing was verified, and the command exits
2. For a package in a project's `build/` folder, the folders of that project that
`PYTHONPATH` names by an absolute path are taken out of the run's environment; a package run
from anywhere else runs with `PYTHONPATH` as it is.

It runs the package's own code. For a package that is not yours, run it in a container or a
virtual machine. The plugin's hook puts an agent's `verify --package` to you before it runs,
unless the package is one this project's `package` or `deposit` wrote, in the `package/` or
`deposit/` folder of its build folder, named by a path the hook can read; under `claude -p`,
or in a tool that cannot ask, such a run is refused. For a package in a project's `build/` folder, it writes what it found to
`build/package-run.json`: when it ran, the digest of the files it ran, the values reproduced,
the scripts not run and why. A release says it: VERIFICATION.md and VERIFICATION.json give the
last run of the package alone and whether its files are the release's, and `deposit --bundle
release` warns (`package-not-run-alone`) where there is no such run, where it was of other
files or where a script it ran did not reproduce its results file. A run that passed a script
over for another reason than a withheld input, for want of an Rscript for instance, is not
warned of: VERIFICATION.md lists the script as not run, and says whether the run passed as it
says it of `verify`. The warning stops nothing: a paper whose
data are all restricted has no script that can run from its package.

`BOUND.md` reads a Markdown manuscript and a LaTeX one alike; of a LaTeX one, the `.tex`
files the LaTeX reader follows from each document's entry. The reader stops at the first
part it refuses, and each binding printed after it, in that file or in a file read after
it, is listed with "after a part the reader refused; heading not known" in place of the
section. A `.tex` file it no longer reaches, or that nothing inputs, is not listed. The
package warns of both (`package-bound-not-read`), and names each such file that holds a
binding.

## Keys, direct identifiers and paths on your computer

Before anything is written, `package` reads every file it would write, and `deposit` every
file of its bundle:

| What | Where | Said as |
|---|---|---|
| A key, token, password or private key | every file that is text | a failure: `package-key`, `deposit-key` |
| A direct identifier | each shared data file: an input declared synthetic or listed in `package.share`, and a data file committed under `analysis/` or `figures/` | a failure until the data custodian signs it off: `package-identifier` |
| A shared data file the tool cannot read | the same files, in a format other than delimited text (`.xlsx`, `.rds`, `.sav`, `.parquet`, an archive) | a warning: `package-data-unread` |
| A path on your own computer | every script, and the files that pin its packages | a warning, one for each script: `package-absolute-path`, `deposit-absolute-path` |

**Keys.** A key is known by its own shape, by the rules of
[betterleaks](https://github.com/betterleaks/betterleaks) that know one so (221 of them, from
OpenAI's, GitHub's and AWS's to a private key's `-----BEGIN … PRIVATE KEY-----`), and by a
literal given to a key's name or a password's in any language's way of writing one:
`token = "…"`, `api_key <- "…"`, `"password": "…"`, `PGPASSWORD=…`, in a script, a
`.Renviron` or a YAML file. That is how a REDCap token or a database password, which have
no shape of their own, are found. A value that only stands for a key, `Sys.getenv(...)`,
`os.environ[...]`, `${TOKEN}` or `your_api_key_here`, is none, and so, in code, is a
variable's name without quotes, `password = args.password`. The finding names the file,
the line and the kind of key, never the key, and nobody signs it off: read the key from the
environment, and revoke it with its provider, since a key in a pushed commit is public
already. No key is ever sent to be tried, and nothing here opens a connection. `check` reads
the scripts git tracks for the same (G1, `key-in-script`), at every stage. Any other finding
that would quote a key, such as G3's quoting of a figure script's line, says
`[key withheld]` in its place, in the text, in `--json` and in a CI job's report, the part of a
key where the quote is cut included, and so do
[`audit` and `compare`](audit.md#the-key-of-each-finding).

**Direct identifiers.** Each column of a shared data file is read for its name and its
values. A name that says a person's name, a date of birth, how to reach someone or a number
that is theirs alone (`name`, `last_name`, `prenom`, `date_of_birth`, `dob`, `email`, `phone`,
`address`, `mrn`, `nhs_number`, `ssn`) is said, written plainly so that `DateOfBirth` is
`date_of_birth`. Of the values: an e-mail address anywhere in a cell (but at `example.com`,
`.test`, `.invalid` and the like, which are nobody's); a French NIR, a Norwegian birth
number, or a Belgian, Swiss or Brazilian national number written in its groups, with its
check; a card number written in its groups with its issuer's first digits and its check. A
number whose check one value in ten to thirty-one passes by chance, or that has no check, is
counted only where it is at least half of its column's values and the whole of each cell: an
NHS number, a Dutch BSN, a Canadian SIN, a US Social Security number, a Japanese My Number,
an Aadhaar, a Polish PESEL, a Turkish identity number, a Spanish DNI or NIE, a Swedish,
Finnish or Chinese personal number (a date before the check does not stop a time stamp or a
record's code from passing it), an unformatted CPF or card number, and an IP address on the
internet. The finding names the file, the column and how many values, never a value; a
column whose header is itself a value is named by its place. The data custodian signs it off
where it is acceptable to them, `manuscript-guard sign --as <them> --finding
PACKAGE/custodian/identifiers`, bound to each file's digest and what was found in it: a
changed file is asked again. Where `authors.yaml` names no data custodian under `roles:`, the
hint says to name one, an author or not.

**Paths.** A home folder (`C:/Users/<name>/`, `/home/<name>/`, `/Users/<name>/`) anywhere in
a script, its comments among them; in a quoted string, a path from a drive's root or a share
of the network; `setwd()` or `os.chdir()` to such a path or to one under `~`. A folder of the
system's own (`C:/Program Files`), or a home every computer or container has
(`/Users/Shared`, rocker's `/home/rstudio`, Binder's `/home/jovyan`), is no folder of yours. The warning names the script, how
many lines and the first, never the path.

What these readings miss is in DESIGN.md's Known gaps.

## The files the options add

Each is made from the project's records, holds no date the records do not give and no
address, and is the same bytes from one run to the next and from one folder to another.

| Option | Adds |
|---|---|
| `--citation` | `.zenodo.json`, the metadata a Zenodo record of the package is made from: the authors as "Family, Given" with their ORCID iDs and affiliations, the keywords, the licence, and as related works the DOIs of the data sources `design/data_sources.yaml` chose. Its description is a fixed sentence about the package. It does not carry `package.doi`, which Zenodo would read as a DOI another publisher gave the files. Refused while `authors.yaml` names no author, or one with no name, since Zenodo requires a record's creators. |
| `--ro-crate` | `ro-crate-metadata.json`, the package described as an [RO-Crate 1.1](https://w3id.org/ro/crate/1.1) and a Process Run Crate; `RELATIONS.md`, what the crate does not state and why; `MODELS.md`, each model of the results the package holds as `manuscript-guard models` prints it, and how many models it leaves out with the results it withholds. It implies `--citation`. |
| `--root-citation` | `CITATION.cff` and `.zenodo.json` at the project's root as well, each only where none is there, which is what GitHub and Zenodo's GitHub integration read. One already there, or made while the package was written, is never written over; the fields where it differs from the package's are named, and a write the system refuses is said. It implies `--citation`. |
| `--companion` | `ro-crate-preview.html`, the companion page described below, and the same file as `index.html` for a site. It implies `--ro-crate`, and needs pandoc. |

The package holds the citation files whatever is asked for at the root.

## What the crate states, and what it leaves out

The crate names every file of the package with its SHA-256 and size, the authors by their
ORCID iDs, each run of a script that wrote results, each drawing of a figure, and each input
the package withholds, by the digest the run recorded and with `package.request` as how to
obtain it. Every run and every drawing names its script, as a Process Run Crate requires:
the script in the package, or, where the package does not hold it, an entity with the path
and the digest its record gives. Whether the script is the one its record names is checked
against that digest, and where it is not, `RELATIONS.md` says so. Any other relationship is
stated only where the files show it holds now:

- each input a run read, where the file in the package, or on your computer for one the
  package withholds, has the digest the run recorded;
- the results a run wrote, where the results file has the digest of its `.sha256` file;
- each file a figure's script drew, where it has the digest its `*.render.json` recorded.

Every other relationship is in `RELATIONS.md`: a script edited after its run, an input
changed since, a figure drawn again by hand, and what no record says, such as which results
a figure was drawn from.

`datePublished` is `package.date` where `paper.yaml` gives it, and otherwise the day the
latest results were written. The tool reads no clock, so where neither is there `--ro-crate`
is refused: RO-Crate 1.1 requires the date. A `package.date` that is no day of the
calendar, `2026-02-30`, is refused too.

## A custodian's sign-off

Where the data custodian restricts sending, the package is written only once they have
signed off its files and their digests. The crate and the citation files are files of the
package, so a package with them is signed off apart from one without:
`PACKAGE/custodian/deposit-citation`, `PACKAGE/custodian/deposit-ro-crate` and
`PACKAGE/custodian/deposit-companion`, with `-with-manuscript` before the suffix for the
package that carries the manuscript.

## The companion page

`--companion` adds one page a reader opens in a browser, `ro-crate-preview.html`, the name
RO-Crate gives a crate's page for people, and its copy `index.html`, to publish as a site.
It is one file: no style, font, picture or script is fetched from anywhere, and its only
script is the Schema.org description of the paper search engines read (`ScholarlyArticle`:
the title, the authors by ORCID iD with their affiliations, the keywords, the licence, the
package's DOI and the crate it is based on, and the version). Every part of it is made from
what the project records, and none is written for it:

1. **Overview and citation**: the title, the authors, the abstract with its values in, how to
   cite the package, the dated events the records hold (the plan kept with the first
   results, each results file written, each revision round, `package.date`), and the
   digests of the results and of the package's files.
2. **Key findings and the evidence map**: the abstract's own sentences that print a value,
   word for word; each value, table and figure the manuscript binds, where, and the results
   file and script it comes from with their digests; and each cited sentence whose passage a
   person judged to support it, with where that passage is in the work. The passage's words
   are the work's, and are not on the page.
3. **Figures, tables and models**: each figure's SVG where its `*.render.json` still records
   it, its caption and alternative text, and where its review stands (not who made it); the
   bound tables; each model's card, as `manuscript-guard models` prints it.
4. **Methods and reproducibility**: how to run each script again and what it ran with, the
   lockfiles, the inputs and whether each is in the package, each sentence of the Methods
   that points at a step of the code and whether either has changed since they were read
   together, and the last run of `verify`, with the date it recorded.
5. **Limitations**: the sections of the manuscript and the supplement titled for them, the
   plan's Deviations as written, what the design check (G12) found, by code, and what no check
   decides.
6. **Co-author verification**: what each author checked with `checker`, and whether each
   author's approval is of the manuscript as it stands.

The page's own parts name nobody but the authors: a reviewer, a figure's reviewer, a
passage's judge or a checker who is no author is said by the role, counted or dated, and a
check's finding is given by its code and where it stands, since its words may name someone;
`manuscript-guard check` says them. The manuscript's prose and the plan's Deviations are
yours, and are printed as you wrote them. Of a results file the package withholds nothing is
shown, and a value of it in the prose reads "[withheld]". The prose is written by pandoc,
whose version MANIFEST.yaml names (`companion_written_with`): the same records and the same
pandoc give the same bytes, from any folder, on any day. Without pandoc, `--companion` is
refused and the package without it is not.

## Staging a deposit

`manuscript-guard deposit` stages one bundle for one place, in
`build/deposit/<target>-<bundle>/`, with an archive beside it and a list of what went in and
what stayed out. It sends nothing and pushes nothing unless you ask it to, as "Sending a
deposit" below says.

```bash
manuscript-guard deposit --target zenodo --bundle preregistration --dry-run
manuscript-guard deposit --target osf --bundle preregistration --retrospective "why now"
manuscript-guard deposit --target zenodo --bundle release
manuscript-guard deposit --target arxiv --bundle preprint
manuscript-guard deposit --target medrxiv --bundle preprint
manuscript-guard deposit --target gh-pages --bundle release
```

| Target | Bundles it takes |
|---|---|
| `zenodo`, `zenodo-sandbox`, `osf` | `preregistration`, `release` |
| `arxiv`, `medrxiv` | `preprint` |
| `gh-pages` | `release` (its companion page) |

Any other pair is refused, with the reason.

| Bundle | What it holds |
|---|---|
| `preregistration` | `design/plan.md`, the data dictionary and its plain CSV, `design/data_sources.yaml`, a README, `CITATION.cff` and `.zenodo.json`. Once `design/plan.frozen.yaml` exists, results have been written from the plan (more than a feasibility script's counts or a data check's, which write none) and it is no pre-registration: it is refused unless `--retrospective "<why>"` is given, and then labelled "Analysis plan, deposited after results were first written on" the day that record gives, with the reason, and the frozen copy beside it. |
| `release` | the package with its crate and its companion page (`package --companion`), its MANIFEST.yaml, `VERIFICATION.md` and `VERIFICATION.json`, the data dictionary as a plain CSV and as REDCap's, and each reporting checklist as a table. Refused while `check --stage submission` fails. |
| `preprint` for arXiv | the LaTeX source as one folder that compiles alone, as `submit` writes it, and a `.tar.gz` of the main document's files; a Markdown manuscript is written as LaTeX first, as `build --latex` does. Both need TeX, and are refused without it. With it, `arxiv_submission_sheet.md`. |
| `preprint` for medRxiv | the `.docx` built offline, or for a LaTeX manuscript its PDF, the supplement, the figures, each reporting checklist as a table, the declarations and the CRediT statement, and `medrxiv_submission_sheet.md`. |
| `release` for `gh-pages` | `index.html`, the companion page, and `.nojekyll`; the git commands to publish it from a `gh-pages` branch are printed, and none is run. |

A preprint is refused while `check --stage submission` fails, as a release is and as `submit`
is: a preprint is public, and held to the submission's standard. It is refused too where its
supplement does not build, as while that is open in Word.

**The data custodian's checks come first**, whatever the bundle, and anything they find
stops it before anything is built or written: a count below `custodian.minimum_cell_count`
in a results file the bundle carries (a release carries those the package holds; a plan and
a preprint carry none), and for a preprint a count the manuscript binds below it (G2's
`count-below-minimum`); an input declared restricted that git tracks; and, once the bundle
is planned, a file of it that is an input declared restricted or that carries a key (above). A count held back ("<5")
that a total of a table the bundle carries gives away by subtraction is warned of, as
`check` warns of one in a table the manuscript binds (G2's `count-recoverable`), and does
not stop the deposit: a total read from a table's label need not be a sum. Every warning
of these first checks is printed with the bundle's own findings, once the deposit goes on. Where the custodian restricts
sending, they sign the bundle off as its list of files and their digests stands:
`manuscript-guard sign --as <them> --finding DEPOSIT/custodian/<target>/<bundle>`, with the
same `--retrospective` reason for a plan deposited that way. Each target is its own sign-off:
`zenodo-sandbox` is not `zenodo`. A release's MANIFEST.yaml is not in what is signed, as it
is not in a package's: it names the commit, which signing changes. The medRxiv `.docx` is
built dated 1980-01-01, so that the document signed is the document deposited; a LaTeX
manuscript's PDF is signed by the folder it is compiled from, the tool's version and the
LaTeX engine, since TeX may write the clock into it. Building the `.docx` replaces
`build/manuscript.docx`, and a build with live Zotero fields loses them until the next
`build`. `--retrospective` with a release or a preprint is refused, by `deposit` and by
`sign`, and `sign` refuses it with a finding that is not a deposit's.

**VERIFICATION.md** says, gate by gate, what `check --stage submission` found, counted and
named by code; what each dimension's gates checked by machine and what no gate decides; the last run
of `verify` in this checkout, with the date it recorded; the last run of the package alone
(`verify --package`), with its date, the scripts it did not run and why, and whether its files
are the release's; the co-authors' checking, counted by
author; each author's approval; and the digests the approvals and the results are held to.
It names no one but the authors, as the companion page does. VERIFICATION.json holds the
same.

**The sheets** list what each server's form asks and what the project records for it, or
"not recorded". What they say of arXiv's and medRxiv's rules is each rule as the sheet names
it: the servers' own pages are what holds. A count the sheet gives, the abstract's length
against arXiv's 1,920 characters or the archive's size, is the tool's own. The Data
availability statement is printed with its bindings filled in, as the abstract is, or, where
it cites or holds what plain text cannot show (maths, a subheading or a listing among
them), the sheet says to copy it from the document.

Every archive is the same bytes from the same files, on any day and from any folder: the
.zip as `package` writes it, the .tar.gz with its members in order, each dated 0 and owned by
nobody, and its gzip stream dated 0.

## Sending a deposit

Three options send, and each only when you give it. Each needs your token in the
environment, and reads it from there only: `ZENODO_TOKEN`, `ZENODO_SANDBOX_TOKEN` for the
sandbox, or `OSF_TOKEN`. The token travels in the `Authorization` header and nowhere else,
and is in no file, record or message the tool writes.

```bash
manuscript-guard deposit --target zenodo --bundle release --reserve-doi
manuscript-guard deposit --target zenodo --bundle release --stage
manuscript-guard deposit --target zenodo --bundle release --publish
manuscript-guard deposit --target osf --bundle preregistration --stage
```

| Option | What it does |
|---|---|
| `--reserve-doi` | Zenodo only. Makes a draft with its DOI reserved, through Zenodo's deposition API. For a release at Zenodo itself, the DOI is then written into `paper.yaml` as `package.doi`, under `package:` with every comment and other line kept, once you type `yes`, or with `--yes`. A plan's DOI is not the package's, and is kept in the receipt only. A test DOI (10.5072), which the sandbox mints, is never written into `paper.yaml`. A second reservation of the same bundle is refused. Where Zenodo makes the draft and its answer is not taken, the draft's id is recorded all the same, so that no second DOI is reserved; to reserve again, delete that draft on Zenodo's page, then remove the receipt yourself: the hooks refuse an agent's Write or Edit of it, though not a removal by a shell command. |
| `--stage` | Stages the bundle as above, with every check first, then sends its archive and each file at its top level. At Zenodo, to the draft `--reserve-doi` made (the two may be given together), each file's md5 checked against Zenodo's answer, then the draft's list of files held to exactly those, then the bundle's `.zenodo.json` put as its metadata; a bundle whose `.zenodo.json` is missing or is not a JSON object is refused before anything is sent. At OSF, as a new private project, its id recorded as soon as OSF answers; a project OSF does not answer is private gets nothing uploaded, then or later. The first file whose md5 differs stops it, and nothing after it is sent. Staging a Zenodo draft again sends each file again under its name, which replaces it; a file an earlier staging left there that the bundle no longer has stops it, by name, for you to delete on the draft's page, since the tool deletes nothing at the host. OSF's project is staged once. |
| `--publish` | Zenodo only. Publishes the draft, only when the bundle, planned again now, is the one staged, by the digest of its files (MANIFEST.yaml left out, as the custodian's sign-off leaves it out); the draft holds exactly the files sent; for a release, every author's approval is of the manuscript as it stands; and you, at a terminal, type the draft's DOI. `--yes` answers none of this. A published record cannot be deleted. Once the request may have reached Zenodo it is recorded, with what Zenodo answered, before anything else is done, and it is never sent again, nor the draft staged again: where the answer was not the one expected, look at the draft's page. These failures published nothing, and `--publish` may be run again: a connection refused, a host name that is no host's, a certificate that failed its check, a TLS handshake that failed, and the token refused (HTTP 401 or 403). Every other failure, a timeout among them, since one while connecting is not told from one while sending, is recorded as sent. |

OSF mints a DOI only for a project or a registration that is public, so `--reserve-doi` is
refused there, and making the project public is done on OSF's own page, so `--publish` is
refused too. arXiv, medRxiv and a site take nothing sent by the tool. `--dry-run` with any of
the three is refused: run it on its own first.

Each answer is kept in `deposit/receipts/<target>-<bundle>.yaml`: the host, the deposit's id
there, its DOI, the links to its bucket and its page, the date of each action, the bundle's
digest, each file's md5 and SHA-256, and what the host answered a publication with. A DOI or
a link a host gives that holds your token, or a character a terminal acts on, is refused
rather than recorded. Each action is appended to `deposit/history.yaml`. Commit both. They
are the tool's to write, and the hooks refuse an agent's edit of either.

G4 holds `package.doi` to the receipt of a release once it is published: a DOI that is not
that receipt's is a warning while the paper is written and a failure at submission
(`deposit-doi-differs`). A DOI you reserved and have not published is registered nowhere
until you publish it, so no reader can resolve it yet: where the paper gives it, as
`package.doi` or as the DOI of a cited work, G4 notes it while the paper is written and
fails it at submission (`deposit-unpublished`), and G7 does not call it unregistered.
`deposit` itself, which runs the check at submission standards before it stages or
publishes a release, leaves that one finding out for the bundle it deposits: publishing is
what puts it right. `submit` is still refused for it, and so is a deposit to another
target, such as a preprint, which would print a DOI no reader can resolve: publish the
reserved deposit first. A
reservation you drop to deposit by hand does not hold the paper to it once the paper gives
the other DOI. A deposit you publish on Zenodo's own page leaves the receipt as it was:
`manuscript-guard lookup --again` then finds the DOI registered, and that counts as
published. `lookup` asks about the works the text cites, so give the deposit an entry in
the reference list with its DOI and cite that entry in the text by its key; a DOI given
only as `package.doi`, or by an entry no sentence cites, is never looked up. A DOI written only inside a gap marker, `[insert 10.5281/zenodo.1234567 once
published]`, names the deposit to no reader (`package-doi-not-named`). A test DOI fails at
every stage (`package-doi-test-prefix`). Without a receipt of a published release nothing
is said of whether `package.doi` is the release's.

The hooks refuse `--publish` to an agent where the command is plainly an invocation of
`deposit`, read as both a POSIX shell and PowerShell read it; they put `--stage` and
`--reserve-doi` to the author, and so any other command that names `deposit` with one of
the three options, a search of these pages or an echo among them. They put to the author an
agent's edit of `paper.yaml` that adds or changes `package.doi`.

What is not known: the clients were run against servers this machine stands up that answer
as Zenodo's and OSF's documentation says, and against neither host itself.
