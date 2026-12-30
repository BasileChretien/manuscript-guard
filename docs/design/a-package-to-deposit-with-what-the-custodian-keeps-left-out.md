# A package to deposit, with what the custodian keeps left out

A journal asks for the code and the results to be deposited where a DOI names them, and the
Data availability statement to cite it. Everything a deposit needs was already recorded: the
scripts, the fragments and their digests, the inputs each read, the language and the version
each was written with, the lockfiles, the plan. Nothing put it together, so an author zipped
a folder by hand, and the folder held what was in it: the stored PDFs of cited papers, a
restricted extract that git ignored but the disk did not, and the review records with the
co-authors' names. `manuscript-guard package` writes `build/package/<name>/` and the .zip of
it. Basile settled four questions on 2026-10-21; each is below.

**What goes in is a list, and an input goes only by the author's word.** The package is made
from what may go, not from the project less what may not, so a folder the list does not name
is never looked in (`deposit/plan.py`): `analysis/` and `figures/` file by file, the
fragments with their digests, the plan, its frozen copy, the data dictionary and the record
of the data sources by name, the literature ledger and `references.bib` (never
`passages.yaml`, which holds the manuscript's own sentences and the names of those who judged
them), the lockfiles, and
the licence. In a repository, a file git does not track is withheld and said, since it may be
data kept out of git on purpose, and so is a link. A folder `paths:` sets to the project
itself is refused, since it would take every file of the project (round 1 of #388), and so is
a file collected at a name the package writes of its own, `paper.yaml` or `README.md`. A
declared input is held out of the folders by its name and by the file it is: another name for
the same file, a hard link, or its name in another case where the system ignores case, is the
input all the same (round 1). One of those records declared as an input, the data
dictionary the data checks read, goes as the record it is, unless it is declared
restricted. Declared paths are compared in one spelling, so that
`./data/raw.csv` declared restricted by one script and `data/raw.csv` declared shared by
another are one input, and restricted (round 2); a path that steps up, "data/../x.csv", is
held to be outside the project as written. An input that goes is held to the files of those
that do not, so that another name for a withheld file stays out with it (the fix round). A
folder `paths:` names that leads out of the project by a link is refused. A project git takes
for part of a repository and cannot list, or one git cannot be asked about with a `.git` at
its root or above it, is refused, since what git would have kept out could not be (round 2);
one git says is no repository, beyond a mount or a ceiling, is none (the fix round). An input
that is itself a results file of the project, one script reading what another wrote, goes in
as results unless it is declared restricted, and then its digest stays out with it and its
counts are not asked to be signed off. An input goes in only when the analysis
declared it synthetic or `paper.yaml` lists it in `package.share`; one declared restricted
never goes, and listing it is refused. Every other input is withheld and listed in INPUTS.md,
with its size, the SHA-256 of its bytes and how to obtain it (`package.request`, required
when anything is withheld), so a copy obtained from the custodian can be checked against the
one the results were computed from. A stored copy of a cited work never goes, and neither do
the review records, `authors.yaml`, the approvals and sign-offs, or the build.

**A fragment is deposited whole, so the custodian's minimum is read across all of it.** G2
reads the counts the manuscript prints, and "<5" in the paper holds nothing back when the
file beside it says 3. Where `custodian.minimum_cell_count` is declared, the package refuses
while a fragment holds a count from one to below it: a value that is a count as G2 reads one,
whatever its display; a table cell past the first column that states one count alone, over a
denominator, with a share in round or square brackets, or both, the share with a point, a
middle dot or a decimal comma, "3/412 (0.7%)" (`count_in_cell`, round 1 of #388), and a
footnote marks after the count or the share or none, "3 (0.7%)*", "3ᵃ (0.7%)", "3^a,b^"
(round 2 and the fix round). A share behind a bound is a share with its percent sign or
without, "3 (<1%)" or "2 (<0.1)" in a column of n (%); a P behind a bound, "1 (<0.001)", reads
the same, and is signed off: requiring the sign let the small count through (the fix round).
A model card's rows
read, used and dropped, its events and its events at each level, and a variable card's rows
missing are counts too (`deposit/counts.py`). The data custodian `authors.yaml` names may sign the list off
(`PACKAGE/custodian/small-counts`), and a list that changes is another statement. Where the
custodian restricts sending, the package is written only once they have signed off its files
and their digests as they stand (`PACKAGE/custodian/deposit`, and `-with-manuscript` for the
package that carries it); a changed script is a package they have not seen.

**The prose stays out.** Whether a manuscript may be deposited before it is published is the
journal's and the author's to say, so BOUND.md lists instead each value, table and figure the
manuscript binds, what it prints and the file and section that print it; `--with-manuscript`
adds the source.

**The supplement is packaged as the main text is** (Basile, 2026-10-21: supplementary material
is held to the same rules). Its tables and figures come from the same folders, so their
scripts, their results and their renders go in with the paper's, are run again by `verify`
in the same way, and their counts are held to the custodian's minimum. BOUND.md lists what
`manuscript/supplementary/` prints beside what the main text prints, each row with its file,
and `--with-manuscript` takes the supplement's source with the paper's. No built document
goes, `supplementary.docx` no more than `manuscript.docx`. The one reading that stays with
the main text is the Data availability statement's: a journal asks for it in the paper, and
`package-doi-not-named` looks for the DOI there (`tests/test_package.py`,
`test_the_supplement_is_packaged_as_the_main_text_is`).

**The tool uploads nothing.** It prints the steps: reserve the DOI where the repository
allows it, write it as `package.doi`, package again so that README.md and CITATION.cff carry
it, upload. Once `package.doi` is declared, G4 warns while neither the Data availability
statement nor a Code (or Software) availability statement names it, and fails at submission
(`package-doi-not-named`). The statements are read in the main text as one, across its files,
as G4 reads it (round 1 of #388). A DOI is named when a statement writes it, bare or in a
link, in any case, in emphasis, a code span or quotation marks, or cites by key an entry that
has it, and not when it writes a longer one that begins the same way.

**What the scripts load goes with them, and the package is run alone** (found on
2026-12-01 in a copy of the example whose analysis imported `lib/helpers.py`; Basile chose
each part on 2026-12-02). `verify` copies the whole project, so it reproduced 70 of 70 values,
while the package, which took `analysis/` and `figures/` only, stopped on ModuleNotFoundError.
In metacheck's British Ecological Society run, 87 of the first 150 papers' scripts stopped on
a file neither deposited nor written by another script (their issue 576). So `package` reads
each script it packages, and each one a results file names as its writer, without running
it (`deposit/code_loads.py`, from `python_code.py` and `r_code.py`): Python's imports where
Python looks for them, the folders the code adds to `sys.path`, R's `source()` and its like,
`box::use()`, `load_all()`. What they load goes where git tracks it, as a file of
`analysis/` does, at its own path, and is read in turn (`deposit/helpers.py`). What stays
out refuses the package (`package-code-left-out`): a file git does not track, a link, a file
of the manuscript's folder without `--with-manuscript`. An import in a `try` that takes the
`ImportError`, and the files of a folder a script sources through `list.files()`, only warn,
since the script may do without them. A declared input goes by the input's rule, and is a note
(`package-code-withheld`), since INPUTS.md says how to obtain it. Code outside the project, or
named by an absolute path, warns (`package-code-outside`); a path the code computes is a note
(`package-code-unread`), not a guess.

`verify --package PKG` is the run that decides (`verify_package.py`). It takes the .zip or
the folder, opens it as `audit --package` does, refuses one where that reading finds
`package-manifest-invalid`, `package-file-missing` or `package-file-changed`
(`NOT_AS_WRITTEN`), and runs `verify` on a copy of the package alone: `verify` copies it out of
the project and empties its results, and runs each script, but not one that declared an
input the manifest lists as withheld, which is said not run with the input and why, never
failed; its results stay in the copy for a script that reads them. It was put beside
`verify`, not under `package`, so that a reader with only the .zip can run it, and `package`
still runs nothing. In a project's build folder it records the run (`build/package-run.json`)
with the digest of the package's files, those the package writes of itself left out, so that
a package and the release made of it are one set of files (`files_digest`). A release says
the run in VERIFICATION.md and VERIFICATION.json, and warns (`package-not-run-alone`) where
none was made of its files or a script it ran did not reproduce its results; it does not
require one, since a
paper whose data are all restricted has no script that can run from its package, and some
runs take days.

**The hook asks before an agent runs a package the project did not write** (Basile,
2026-12-03: "Yes, add the hook", and of when, "Unless it's this project's own"). `audit
--package` was already put to the person, since its report quotes a manuscript sent in
confidence; `verify --package` runs the package's own code, which a journal or a colleague
may have sent, with the person's permissions. The submission guard answers "ask"
(`hooks._runs_a_package`), and refuses where the tool cannot ask, for every `verify
--package` in the command but one whose path, read as written from the folder the event was
sent from, leads into the `package/` or `deposit/` folder of the build folder that project's
`paper.yaml` names. That is where `package` and `deposit` write, and what `package` prints
as the next step, so the author's own loop is not interrupted. A path with a variable, a
wildcard or a home folder, a relative one after a change of folder in the command, and a
`--package` with no path are not read as the project's own, and are asked; an absolute path
is read wherever it stands, since agents put `cd <folder> &&` before a command and `package`
prints the path absolute (round 1 of #945).

The package refuses while G1 fails, as `submit` does while the submission check fails, and
`--skip-checks` writes it with MANIFEST.yaml saying so. No file it writes holds a date or a
clock, and the .zip gives every entry the same date and holds them in order, so two packages
of an unchanged project are the same bytes and a custodian's sign-off of one holds for the
other. The commit, the tree's state and the version of the tool that packaged it are in
MANIFEST.yaml, which nobody signs. Each file copied is hashed again in the package and held to
the plan's digest; one that changed in between stops the package.

**A crate states what the files show, and RELATIONS.md the rest** (Task 4, the design
Basile accepted on 2026-10-28). Each option is the author's to ask for, and the package
without them is the bytes it was. `--citation` adds `.zenodo.json` (`deposit/metadata.py`):
the authors as "Family, Given" with their ORCID iDs and affiliations, the keywords, the
licence, and as related works only the DOIs of the data sources
`design/data_sources.yaml` chose, under a fixed sentence about the package, since what the
paper found is the paper's to say; never `package.doi`, the package's own (see Known gaps),
and it is refused where `authors.yaml` names no author, or one with no name
(`package-no-creators`), rather than naming a creator nobody listed. `--ro-crate` adds `ro-crate-metadata.json`, an RO-Crate
1.1 and a Process Run Crate (`deposit/crate.py`), with `RELATIONS.md` and, where models were
fitted, `MODELS.md`, the G15 cards as `models` prints them (one function writes both,
`cards.py`), of the models of the fragments the package holds only: a card of a withheld
fragment would publish its rows and events, which the custodian's minimum was never read
against, so MODELS.md says how many it leaves out and why. What G15 says of the Methods'
wording and of a variable's data is left out of it, since held to the held models alone it
would say a model the Methods name was fitted by none: `check` says it. A card's trials
are counts the minimum reads too, since they are printed (round 1 of #454): the list of
small counts is then another list for a fragment whose card has trials, so a package the
custodian signed off before is to be signed off again (`PACKAGE/custodian/small-counts`),
and a default package with a card of fewer trials than the minimum is refused until it
is. Every entity is made from a record: the authors with no address, each file of
the package with its digest and size, each run of a script from its fragment, each drawing
of a figure from its `*.render.json`, each withheld input by its recorded digest with
`package.request` as its conditions of access, and the paper as a contextual article based
on the package, its source a part of it only with `--with-manuscript`. Each action names its
script as its instrument, which the profile requires: the file in the package, or a
contextual entity with the recorded path and digest where the package lacks it; whether it
is the script whose `generated_by_sha256` (or `rendered_by_sha256`) the record holds is
said in RELATIONS.md where it is not. Every other relationship is in `@graph` only where it
holds now: an input has the digest the run recorded, a fragment the digest of its
`.sha256`, a file a figure's script drew the digest its `*.render.json` recorded. A crate that states a link the record names and the files do not
bear out describes a package nobody ran; so each such link, and each no record makes, is a
row of RELATIONS.md, under "not as recorded" or "not recorded". `datePublished` is
`package.date`, a new optional field, or the day the latest results were written; no file
reads the clock, and a crate with neither is refused (`package-crate-undated`), RO-Crate 1.1
requiring the date. JSON is written with its keys sorted, the entities in order and `\n` line
ends, so that two packages of an unchanged project, made in two folders, are one set of
bytes. `--root-citation` writes `CITATION.cff` and `.zenodo.json` at the project's root
only where none is (decision 7(a)): one there is the author's, is never written over, and
the fields where it differs are named. The crate and the citation files are files of the
package, so where the custodian restricts sending a package with them is another package to
sign off (`PACKAGE/custodian/deposit-citation`, `-ro-crate`). The tests are in
`tests/test_ro_crate.py`, and the corruption cases, a script edited after its run, an input
changed and a figure redrawn, each listed in RELATIONS.md and only the last two left out of
`@graph`, and a model of a withheld fragment kept out of MODELS.md, in
`tests/test_corruption.py`.

**The companion page is a reading of the records, and says nothing of its own** (Task 4,
part B, the design Basile accepted on 2026-10-28). `package --companion` (decision 3(a): a
flag, not a command) adds `ro-crate-preview.html`, the name RO-Crate 1.1 gives a crate's
page for people, and the same bytes as `index.html` for a site. It implies `--ro-crate`,
whose crate the page's JSON-LD names as what it is based on; the crate does not list the
page, which is its preview and none of its data. The page is one file
(`deposit/companion.py`, `companion_evidence.py`, `companion_parts.py`): its style inline,
each picture a data URI, and no script but its Schema.org `ScholarlyArticle` (headline,
authors by ORCID iD with their affiliations, keywords, licence, `isBasedOn` the package's
DOI, the crate and the chosen data sources' DOIs, `identifier` the recorded DOI, `version`
one more than the revision rounds), every `<`, `>` and `&` in it written as an escape. Its
six sections are each made from a record. The overview: the abstract, a citation of the
package, the dated events the records hold (the plan kept with the first results, each
results file written, each revision round received, `package.date`), a digest of every
results file by name and bytes, the set `fragments_digest` reads for `check` and `verify`
(the withheld ones too: their digest, not what they hold), taken in the order of the names'
POSIX spelling so that it is one on every system (`fragments_digest` orders by path, which
on Windows ignores case), and a digest of SHA256SUMS's lines for every file but the page, its
copy, the crate, RELATIONS.md, MANIFEST.yaml and SHA256SUMS. The key findings are the
abstract's own sentences that print a value, word for word with the values in (decision
1(a)); the evidence map is BOUND.md's rows from the same `bound_rows`, with each results
file's digest, its script and the script's recorded digest; a sentence that cites a work is
shown with its G7 passage only where the passage is in the stored copy and a person judged
that it supports the sentence as it reads, and then by its locator, never its words
(decision 4(a)). The figures: a picture, the SVG, only where the file in the package is
the one its `*.render.json` records, the script beside it the one that drew it, and no
record ties it to a file the package withholds: an input its `*.render.json` lists, which
no writer of the tool records yet (only a record edited by hand holds one), or one a run of
its script declared it read, compared in the case the system compares names in. Which
results a figure was drawn from is otherwise recorded nowhere, so a figure drawn from a
withheld file that no record names is shown, the usual case. The
caption, a
Markdown legend after the binding or the one caption of a LaTeX float that holds the figure
alone; the alternative text; where G10 says the review stands, and when, but not by whom.
The bound tables from their fragments, and the G15 cards of the held models by
`model_cards` with `cards_only`, as MODELS.md has them, so that a kind only a withheld
results file fitted is not said to be unfitted; the lines it writes for G15's findings are
left out and the findings under a card listed by their code and place. The methods: each
script and how to run it, what each run recorded of its language and platform, the lockfiles with whether the runs recorded the same
digest, the inputs, each Methods claim with its step and where it stands against
`methods.lock`, and the last run of `verify` with the date it recorded. The limitations: each
section of the manuscript or the supplement titled for them, the plan's Deviations as
written, G12's findings by their code and place, and each dimension's `unchecked` from
`assurance.py`. The co-authors: `checker`'s decisions counted by author, anyone else counted together and not
named, and each author's approval, current or given to an earlier manuscript.

Prose goes to pandoc in one document, each piece after a mark, and comes back cut at the
marks: two runs for the whole page (`deposit/prose.py`). Pandoc's reader has every extension
that passes HTML or TeX through or sets an attribute turned off; a picture becomes its
description, a link not to the web or an address its words, a footnote its text in
brackets; pandoc's user data directory is not read. Without pandoc `--companion` is refused
and the rest of `package` is not, nor is a sign-off of a package without the page: a record
the page cannot read stops the page with what stopped it, and `sign` leaves out only the
page's variant, and says so. The page's own parts name nobody from a record but the authors
`authors.yaml` lists, in the byline and beside their approvals: a reviewer, a figure's
reviewer, a passage's judge, a checker or a role's holder is said by the role, counted or
dated, and a gate's finding (G12's, G15's; G10's as a fixed phrase for each code) by its code
and place, never its words, since a message may name whoever a record names. Its place is
printed only where it is a file the package ships, the manuscript, the plan or paper.yaml; a
record under `review/` is placed by the folder of its round, since a named reading's file is
called after its reader; any other by no place. A finding is given as `check` gives it at
the project's stage (`policy.apply_stage`), the design rounds read as `check` reads them at
submission. No record's text can address a piece of the prose: the mark that holds a
piece's place is a character `esc` takes out of every record's text. Nothing is taken
out of the page once it is written: a round of review found a scrub of names from the written
page both missed names and changed words and authors' names, so the page prints no such text
instead. The manuscript's prose and the plan's Deviations are the authors' text, published
with the paper and the package, and are printed as written, with the plan's comments blanked
as the manuscript's are; the design's "no reviewer or checker names" is about what the page
itself lists. Of a results file the package withholds nothing is shown, its values printed
as "[withheld]" in the prose too, and what the page shows is held to the plan's own list of
the results files it withholds (`shows_nothing_withheld`): one held by mistake stops the
page. So a count below the custodian's minimum the page shows is one of the package's own,
which its small-count check refuses until the custodian signs it off. The bytes are a
function of the records and of pandoc: no clock, no path of the computer (a finding's place
is from the project's root), no version of the tool (MANIFEST.yaml names it, and pandoc's as
`companion_written_with`), records sorted, and `\n` line ends. A package with the page is
another package for the custodian to sign (`PACKAGE/custodian/deposit-companion`), and it
holds more than the files of the package: every approval, every checker's decision, every
run of `verify`, a figure review and a G12 finding changes the page, and so stales the
custodian's sign-off of the package with the page, which is signed again. The tests
are in `tests/test_companion.py`: each section from the example and from records a test
adds, a LaTeX manuscript and a supplement, the page twice and from another folder the same
bytes, the fragments and every mapping of the results in any order the same bytes, a date
only where a record has it, no name but the authors', no passage's words, a G12 message
by its code, no word changed for a name, and one script, whose JSON-LD parses. In
`tests/test_corruption.py`, the values of a results file the package withholds are never in
the page, one held by mistake stops it, and a small count the page would show stops it.

**A deposit is staged where it can be read, and the custodian is asked first** (Task 4,
part C and its third pull request, the design Basile accepted on 2026-10-28). `deposit
--target <target> --bundle <bundle>` (`deposit/command.py`) writes
`build/deposit/<target>-<bundle>/` and its archive, and sends nothing unless asked (below).
A pair that makes no sense, arXiv with
a plan or a site with a preprint, is refused with the reason (`bundles.PAIRS`). The order is
the point. First the data custodian's checks (`deposit/preflight.py`): the small counts of
the results files the bundle carries, through `package`'s own reading of them and its
sign-off (`PACKAGE/custodian/small-counts`); for a preprint G2's `count-below-minimum` over
the manuscript, since a preprint prints it; `check_restricted_inputs`; and Task 3's check of
a masked cell recovered by subtraction from a table the bundle carries,
`gates.custodian.recoverable_cells` (`count-recoverable`). A release is
taken to carry the results files the package holds, and so is the site, whose page shows
them; a plan and a preprint carry none. Anything these find stops the deposit before
anything is built. Then a release, the site that is its page, and a preprint are held to
`check --stage submission`, as `submit` is: a public preprint is held to the submission's
standard (Basile, 2026-10-28). Then the bundle is planned in memory, a list of `plan.Entry` with their digests, and
refused where a file of it is an input declared restricted, by its name, by the file it is,
or by its bytes, those a run recorded or the input holds now, since `pack_latex` copies each
file the LaTeX build read into the arXiv folder under a name of its own
(`deposit-restricted-input`), where two of its files share a name in the case a system that
ignores case reads (`deposit-name-taken`), and, where the custodian restricts sending, until
they have signed off its list of files and digests as it stands,
`DEPOSIT/custodian/<target>/<bundle>`, through `sign_offs.settle` as every sign-off is. Each
target is another place, so `zenodo-sandbox` is signed off apart from `zenodo`. A release's
MANIFEST.yaml is left out of that list, as `package` leaves it out of its own: it names the
commit and whether the tree is clean, which writing the sign-off changes, and every file it
lists is in the list by its own digest (round 1 of #460). What is signed is the bytes that
go out, so a document `deposit` builds is built to the same bytes every time: the medRxiv
`.docx` is built with `SOURCE_DATE_EPOCH` set to 1980-01-01, the date the archives' members
carry, by which pandoc dates the .docx's members and its core properties, and the build's
stamp dates its own part as pandoc dated the rest (`preprint.fixed_date`,
`roundtrip.stamp_into`). Not the last commit's date, which committing the sign-off would
move. A LaTeX manuscript's PDF is compiled by the author's TeX, which may write the clock
into it and which the tool never runs in a test, so it is signed by what it is compiled
from: every file of the folder and their digests, with the tool's version and the LaTeX
engine the journal's profile names (`preprint.built_from`, Known gaps). The stamp's own
part is a Unix member, as the archives' are, so that the system a `.docx` is signed on is
not written into it (round 2 of #460); its bytes still depend on pandoc's version and on the
zlib that compresses it, so a custodian who signs on one machine may have to sign again on
another (Known gaps). A restricted input is looked for by both digests a run
records, the one blind to line endings and `raw_sha256`, so that a verbatim copy of a CRLF
input is found with its original gone. The
package's findings that the deposit asks itself, its small counts and its own sign-off, are
left out of a release's report, so that the custodian signs one list. Only then is anything
written (`deposit/archive.py`): the folder, its SHA256SUMS, and the .zip `package` writes or,
for arXiv, a .tar.gz of the source with its members in order, each dated 0, owned by user and
group 0 with no names and mode 644, in the POSIX format, and the gzip stream dated 0 with no
name in it, so that the same files are the same bytes from any folder on any day. A plan is
no pre-registration once `design/plan.frozen.yaml` records the first results (counts of what
the data hold record none, and the README says the plan may rest on them): the bundle is
then refused unless `--retrospective "<why>"` is given, and it is labelled "Analysis plan,
deposited after results were first written on" the day the record gives, with the reason and
the frozen copy (`bundles.preregistration`); the custodian signs a plan deposited that way
with the same reason (`sign --retrospective`), since its README holds it. `--retrospective`
with a release or a preprint, which hold no plan to label, is refused (exit 2) by `deposit`
and by `sign`, and is never written into a command the refusal suggests; `sign` refuses it
with any finding that is not a deposit's too. The release is the
package with its crate and companion page, its MANIFEST.yaml, the dictionary's exports, each
reporting checklist as `submit`'s table, and VERIFICATION.md and .json
(`deposit/verification.py`, decision 5(a)): `check --stage submission` by gate, counted and
named by code; each dimension's machine line and what no gate decides, from `assurance.py`, without
the lines that name a panel's readers, a figure's reviewer or a passage's judge, by decision
4(a); the last `verify` run as `build/verify.json` records it; `checker`'s counts by author;
each author's approval; and the document, front and results digests the approvals and
`check` hold to. The arXiv bundle is `pack_latex`'s folder, or for a Markdown manuscript
`build --latex`'s, both needing TeX, the main document's files only, with
`arxiv_submission_sheet.md`; the medRxiv bundle is the `.docx` built offline, or a LaTeX
manuscript's PDF, the supplement, the figures, the checklists, the declarations and the
CRediT statement, with `medrxiv_submission_sheet.md` mapping each question of the form to
what the project records or "not recorded" (`deposit/preprint.py`, `deposit/sheets.py`). A
figure is one of the formats `submit` packs; a picture in another (`.jpg`, `.jpeg`, `.svg`)
and a link are each named as left out, a link as `package` withholds one. The sheet names
each author as `authors.yaml` spells them, with "ORCID not recorded" where it gives none,
every affiliation, and an affiliation id that `affiliations` does not list as not recorded,
which no gate reports; two authors marked corresponding are said to be two. The Data
availability statement is printed as the document prints it: its bindings are their
displays, as the abstract's are, a LaTeX formula is read as maths as the abstract's is, and
pandoc writes it as plain text by the abstract's rule, its paragraphs and no-break spaces
kept (`submission.plain_passage`); it is read as written (`sheets.statement_source`), its
listings not blanked as G4 blanks them. Where anything is left that plain text cannot show,
a citation, a footnote, maths, a subheading, a listing, a bracket or a binding left
unfilled, the sheet says to copy it from the document and prints none of it (round 2 of
#460). What
a sheet says of a server's rules is the rule as the sheet names it: the abstract's length
against 1,920 characters and the archive's size are the tool's counts, the limits arXiv's.
The site is `index.html` and `.nojekyll`, and the git commands to publish them are printed,
never run; they take the `gh-pages` branch where it is, here or on the remote, and make it
where it is not, one command a line with no `||`, which Windows PowerShell 5.1 does not
parse, and say to use the worktree where the branch is checked out already. The tests are in `tests/test_deposit.py`: every bad pair, each bundle's files, the
retrospective label, each check of the custodian's stopping it with nothing written, the
sign-off and its staling, a release refused while the submission check fails, the archives
twice and from another folder the same bytes, both sheets, the site, and no connection
opened; the preprint bundles with LaTeX and Word stood in for, so that no test compiles. In
`tests/test_corruption.py`, a count planted in a table stops a release and the site before
anything is built, a restricted input a plan would carry stops it, one copied into a LaTeX
folder under another name is found by its bytes, and a release's sign-off does not change
with its MANIFEST.yaml. A verbatim copy of a CRLF restricted input is found by its raw
digest, a PDF compiled with another engine is signed off again, a stray `--retrospective`
leaves the small counts unsigned, and a statement with a LaTeX formula, a subheading or a
listing is not printed in the medRxiv sheet.

**A deposit is sent only when the author asks** (Task 4, its fourth pull request; decisions
2(a) and 6(a) of 2026-10-28). Three options of `deposit` send, each opt-in and each with a
token the author keeps in the environment, `ZENODO_TOKEN`, `ZENODO_SANDBOX_TOKEN` or
`OSF_TOKEN`, never in the repository (`deposit/remote/`). The client is `urllib` with the
transport an argument, as `lookup` and the panel's are (`remote/http.py`): https only, plain
http to this machine only, no redirect followed, no proxy for loopback, the token in the
`Authorization` header and nowhere else, and every message built from a host's words
scrubbed of any four characters of it in a row (`panel.client.without_key`); a token
refused gets our words, since a host's may quote it. A link a host gives is followed only to
the origin it came from: Zenodo names the bucket the files go to, and a bucket on another
host, scheme or port is refused before the token goes there. Zenodo is spoken to through its
legacy deposition API, as developers.zenodo.org documents it, read on 2026-10-28: `POST
/api/deposit/depositions` with `metadata.prereserve_doi` true makes a draft and reserves its
DOI, given at `metadata.prereserve_doi.doi`, with the bucket at `links.bucket`; `PUT
<bucket>/<name>` takes a file and answers its `checksum` as `md5:<hex>`; `PUT
/api/deposit/depositions/<id>` takes the metadata; `POST .../actions/publish` publishes,
answered 202. The page does not say the API is deprecated, and presents it alongside the
records API; the sandbox, `sandbox.zenodo.org`, takes its own token and mints 10.5072 DOIs.
OSF's is `POST https://api.osf.io/v2/nodes/` with `public: false`, then WaterButler's `PUT
https://files.osf.io/v1/resources/<id>/providers/osfstorage/?kind=file&name=<name>`, answered
201; the md5 is read from the file entity's `extra.hashes`, which the WaterButler page does
not document (Known gaps), and a file OSF gives no md5 for stops the staging as one whose md5
differs does. `--reserve-doi` (Zenodo) refuses a second draft for a bundle that has one, and
for a release at Zenodo itself writes the DOI into `paper.yaml` as `package.doi`, once the
author types yes at a terminal or gave `--yes`, through `paper_edit.set_package_doi`: the
`set` command's editor taught one nested key, the value replaced where `doi:` is a line of
its own and a line added under `package:` at its keys' indent where it is not, read back as
the old settings with that one key changed, held to the schema, and written atomically; a
`package` in braces is refused. A test DOI, 10.5072, is never written: the target is the
sandbox, or the prefix is the test one, or the editor refuses it, three guards for one rule.
A plan's DOI stays in its receipt. `--stage` runs `deposit`'s whole staging, every check of
the custodian and of the submission first, then sends the archive and each file at the
bundle's top level, so that a reader opens the README on the record's page; each file's md5
is held to the host's answer, and the first that differs stops it with nothing after it
sent. At Zenodo the draft's list of files is then held to exactly those sent, a file nobody
sent refused by name, and the bundle's `.zenodo.json` is put as its metadata with the
reserved DOI kept, the answer's DOI held to it. At OSF a private project is made, and staged
once. `--publish` (Zenodo) plans the bundle again, every check with it, and publishes only
when its digest is the receipt's: the files and their digests as the custodian signs them,
MANIFEST.yaml left out, since it names the commit, which committing the receipt changes.
The draft's files are held to the receipt's md5s, so that a file changed on the host's page is
not published; for a release, every author's approval is of the manuscript as it stands
(`check_approvals` says nothing), since its companion page prints the manuscript's abstract;
and the author types the draft's DOI at a terminal, which standard input that is no terminal
cannot do. `--yes` answers none of it (decision 2(a)). Once the publication is sent it is
recorded in the receipt and the history, with what the host answered, before anything can
raise (`publish_sent_on`, `publish_answer`), and a run again refuses to send it twice: an
answer that is not the one expected, another DOI or none, is said and kept, not swallowed
after the one act that cannot be taken back (round 1 of #467). Only a request that may have reached the host is recorded so: a connection refused, a host name that is no host's, a certificate that failed its check, a TLS handshake that failed (`http._before`), or the token refused (401, 403), published nothing, and a later `--publish` tries again; every other failure stays recorded, a timeout among them, since urllib does not tell one while connecting from one while sending (round 2, and the fix-only round). A record that cannot be written is said loudly, with what to add to the receipt by hand, and the exit is 1 (round 2). A reserve answer that is refused records the draft's id, so that a run again reserves no second DOI, and says the way out, the draft deleted on Zenodo's page and the receipt removed by the author, and `--stage` is refused once a publication was sent (round 2). OSF's `--reserve-doi` and `--publish`
are refused with the reason: it mints a DOI only for what is public, and making a project
public is the author's, on its own page. The OSF project's id is recorded as soon as OSF
answers, before its answer is judged, so a run again never makes a second project; one OSF
did not answer is private gets nothing, then or later (round 1). The bundle's `.zenodo.json`
is read and held to be a JSON object before anything is sent, exit 2 where it is not. Every
string a host returns is either said through `Client.plain`, the scrubber with terminal
control characters taken out, a file name, a checksum, a DOI, a host name; or, where it is
recorded or printed whole, a DOI, a bucket or a page link, held by `Client.kept`, which
refuses one that holds the token, or eight of its characters in a row, or a character a
terminal acts on, before it is written anywhere (round 1, blocking). Each answer is recorded in
`deposit/receipts/<target>-<bundle>.yaml` (host, id, DOI, bucket and page links, each action's
date, the bundle's digest, each file's md5 and SHA-256, the publication's answer) and
appended to `deposit/history.yaml`, which is opened for appending and never rewritten; both
are in the hooks' FORBIDDEN. `guard_submission` reads the command's words as both shells read
them, as the guards of `set` and `checker import` do (`_command_words`), so a `;`, `&` or `|`
inside quotes ends nothing; it refuses `deposit --publish` to an agent, "run it yourself",
only where both readings are clean and an invocation is plainly the tool's `deposit`, and
puts `--stage` and `--reserve-doi` to the person, as it does any other command that names
the tool, `deposit` and one of the three options, a grep, an echo or a pull request's body
(round 1); refused where the tool cannot ask. `guard_write` puts to the
person an Edit or Write of paper.yaml after which `package.doi` is not what it was, and a
patch whose lines name a `doi:`. G4 holds the DOI: `package-doi-test-prefix` fails a 10.5072
`package.doi` at every stage, and `deposit-doi-differs` warns while `package.doi` is not the
DOI of a release a receipt records as published (`published_on`), whose DOI is not a test
DOI (10.5072), and fails at submission; a draft reserved or staged and not published is said only
where the paper gives its DOI, as `package.doi` or a cited work's (`deposit-unpublished`, a note, and a
failure at submission, athlete-leakage-study A1-A2), since the author may drop it and deposit by hand
(round 1), and a lookup that found the DOI registered counts as its publication
(`gates.data_statement.check_deposit_doi`); with no such receipt it says nothing. The tests
are in `tests/test_deposit_remote.py`, against a server on a loopback port that answers as
the two APIs are documented to: the token in the header and in no URL, body, file or
message, a part of it a host echoes scrubbed; a redirect refused, from a table and from the
server; a link to another host not followed and nothing sent; a host that does not answer
said in our words; an md5 mismatch stopping at that file, at Zenodo and at OSF; a file the
draft holds that nobody sent; publishing refused without the typed DOI, with a wrong one,
with `--yes` alone, on a bundle changed since staging, on a draft changed at the host, and on
a release an author has not approved, then staged again and published; a sandbox DOI and a
test DOI from Zenodo itself never written; a release's DOI written with every comment kept;
OSF's refusals; and, from round 1, the token planted in each field a host answers with, a
publication answered unexpectedly or refused and recorded, never sent twice, a
`.zenodo.json` missing or not an object refused before anything is sent, and an OSF project
not answered private recorded and given nothing. In `tests/test_hooks.py`, the ask, the deny,
a quoted `&`, a command that only names the option asked and not refused, and the guarded
edit; in `tests/test_corruption.py`, both G4 codes, and a reserved draft never published
saying nothing.

**The plan is told to a program as it is printed (2026-12-30).** The desktop app makes the file and
shows what is in it, what is left out and why, and asks the person what may be shared (R16 of its
needs). `package --json` gives that, with `--dry-run` or without, in the shape of
`packaging.schema.json` (`package_told.py`), and decides nothing: `tests/held_json.py` holds every
package the suite plans or writes to it and to the lines it printed. Each input carries the reason it
goes or stays as a code, and `shareable`, whether `package.share` is what lets it go, so that a page
asks about no input whose answer changes nothing. The answers are written by `set`, and the archive
is put on the repository's page by the person: the app sends nothing.

What this rests on: deterministic tests in CI (`tests/test_package.py`): the example packaged,
unzipped and run again by `verify` from the unpacked folder with every value reproduced; an R
analysis the same way where R is installed; a restricted input, an input nobody declared
shareable, a pointer in place of an input, a file git does not track and a cited work's stored
copy each left out of the folder written; each kind of small count refusing it; the
custodian's two sign-offs; every digest of the manifest; and the generated reading of a cell
and of a DOI (`tests/test_properties.py`). It has not been used on a real deposit.
