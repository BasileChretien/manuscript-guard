# Each figure, table and number links to the script that made it, at its commit

A reader of a draft or a preprint who wants to know where a number came from has only the
paper's word for it. With `code_links: true` in `paper.yaml`, the build writes a link after
each table and figure to the script that made it, as the repository holds it at a commit, and
a page beside the document lists every bound value, table and figure with its script, its
commit and its inputs. This is the "click a number, see where it came from" output Basile
chose on 2026-11-04. The idea is showyourwork's (MIT), which prints a GitHub icon beside each
figure. It links at HEAD, turns only GitHub remotes into addresses, and does not check that
the script at that commit is the one that ran; this design does. The four choices below are
Basile's of 2026-12-15, each the one recommended to him.

**What is recorded.** A results fragment already names its script by its path from the
project's root (`generated_by`), with its digest, line endings left out
(`generated_by_sha256`), and the commit checked out when it ran (`vcs.sha`). A figure's
record of drawing (`<stem>.render.json`, written by `render.record()` and by R's
`mg_record()`) names the script by its file name alone, which G3 looks for beside the figure,
and no commit. Both emitters will add `rendered_by_path`, the script's path from the
project's root, and `vcs`, written as a fragment writes it. The schema stays
`manuscript-guard/render/1`: both keys are optional, and a record without them is read as
before, its script looked for beside the figure and HEAD the only commit tried. R writes the
same bytes as Python for the same inputs, as it does now, and `tools/r_version.py` records that
the R package changed, so that its version is raised with the next release.

**Which commit a link names.** A script is linked at a commit only where the file there is
the script that ran: its digest, line endings aside, is the one recorded. Two commits are
tried in turn: the one recorded when the script ran, then the build's HEAD. The second is the
common case. An author edits a script, runs it, then commits and pushes, and the recorded
commit holds the script as it was before the edit. A repository that squash-merges also loses
the recorded commit from every branch of the remote, while its main branch holds the same
file. Either commit must be on a branch of `origin` as the last fetch saw it (`git
for-each-ref --contains <sha> refs/remotes/origin`), so that the link leads somewhere; a
commit only on the author's computer gets none (Basile, 2026-12-15). A recorded commit the
repository does not hold, one made in another clone and never fetched, is asked about first
(`git cat-file -e <sha>^{commit}`), since `for-each-ref` stops with an error on it rather than
listing nothing; it counts as not on `origin`, and HEAD is tried.

The test is the script's, not the tree's. `vcs.dirty` says whether anything in the tree
differed from the commit when the script ran, and after the first script of a pipeline it is
nearly always true, since each run rewrites its results file with the time it ran. A link
withheld whenever it is true would be withheld from nearly every figure. So a link claims what
the digest proves: this file, at this commit, is the script that ran. It does not claim that a
module the script imported was the same, nor its data. The page says whether the tree was
clean when it ran, and "not recorded" where git did not say. A `git status` that failed or ran
past its limit, ten seconds in Python, was read as one that listed no file, and the record
called a changed tree clean. `dirty` is now left out there, by the Python and the R emitter
alike, rather than written as null, which the schema refuses and an older copy of the tool
would fail the results for. git is asked with `core.fsmonitor` off, as in most of the
package's calls: with it on for every repository, the first `git status` in one starts a monitor and
waits for it, past the limit in 15 of 40 repositories asked eight at once (2026-12-24).

**The address.** `git remote get-url origin` is turned into a web address for three hosts,
github.com, gitlab.com and codeberg.org, from an `https://`, `ssh://` or `git@host:` remote.
Only the host and the repository's path are kept, without a trailing `.git` or `/`. A user
name, a token, a port or a query in the remote's address is never written: a token in an https
remote is the case that matters.
Each link is written the way its host shows a file at a commit:

- GitHub: `https://github.com/<owner>/<repo>/blob/<sha>/<path>`
- GitLab: `https://gitlab.com/<group>/.../<repo>/-/blob/<sha>/<path>`
- Codeberg: `https://codeberg.org/<owner>/<repo>/src/commit/<sha>/<path>`

The path is from the repository's root, which is not the project's where the project is a
folder of it, as the worked example is (`git rev-parse --show-prefix`), and each of its parts
is percent-encoded. Another host, a self-hosted GitLab included, gets no links, and neither
does a repository with no remote named `origin`; the build says why. A setting naming the
address can come later, for someone who needs a mirror.

**A repository that may be private.** The build cannot tell offline whether a reader can open
the repository, and asking the host would make an offline build write different links from a
connected one. So it writes them, and says each time that readers can follow them only once
the repository at that address is public (Basile, 2026-12-15).

**In the document.** The setting is off when absent, and `manuscript-guard set code_links
true` writes it (Basile, 2026-12-15). With it on, each table and figure that a binding places
gets a paragraph of its own after it, in a style of its own (`Code Link`), holding one link
whose text is "Code". A table's goes after the table. A figure's goes after its caption, where
a caption paragraph follows the figure (`figure_caption.lua` already finds it), and directly
after the figure otherwise. The figure's image carries the address as an attribute, and the
filter places the paragraph, so the caption stays the author's text. The attribute is on the
image and not on the span round it, since only a figure with alternative text is placed in a
span (`assemble.py`). The supplement gets the same. So does `build --latex`, where pandoc
writes the link as `\href`: that build runs the same filter. Its check that the digits pandoc
wrote are the Markdown's reads no link's address, which holds the digits of a commit's name,
and its pattern for a figure's alternative text (`_FIGURE`, which LaTeX does not print) takes
the attribute after the image, or that text's digits would be counted as missing. A number in the
prose gets no link in the document, since one for every number would bury the text; numbers
are on the page. A table or figure with no link gets no paragraph, and the page says why.

`import` compares a returned document with the one sent, built again. A paragraph in the
`Code Link` style that holds the one word of the link is the build's: it is left out of both
documents `import` compares, of the record of what each paragraph printed and of what the
proof reads, so a co-author who deletes one changes nothing, and the next build writes it
again. One whose text a co-author changed is text of theirs, and `import` reports it.

The same links and page are written by `submit`, for the journal's pack, and by the preprint
`deposit` builds (Basile, 2026-12-16). `submit --document`, which packs a copy a co-author
edited, builds no document and so writes none.

**The page.** `build/code-links.html` is written beside the document. It is self-contained,
as the package's companion page is, with its style in it, and it holds no script of any kind.
For the main document and the
supplement, it lists each table and figure placed and each value bound, by its key and where
it is bound (file and line), with:

- its script, linked at the commit;
- the commit's first nine characters, linked to the commit;
- whether the tree was clean when the script ran;
- the inputs the fragment names, by path, marked restricted or synthetic where it says so.
  They are named and never linked, since an input may not be in the repository. A figure's
  record of drawing names no inputs, so a figure's row names none.

An item with no link says why: no record of what drew the figure, a record written before
scripts were digested, the script changed since it ran, the commit not on `origin`, or a
remote the build cannot turn into an address. A harvested fragment's script is the one
`harvest.yaml` declares, which nothing saw run, and the page says so. A literature value
(`{{lit.key}}`) comes from a source, not a script, and is left out. The page's bytes depend
on the manuscript's sources, the records, the address of `origin`, its branches as the last
fetch saw them, HEAD and the files at each commit, with no clock and no path of the computer.

`package --companion` already prints an evidence map from the same records, for a deposit,
where the code travels in the package. It is unchanged. The page is for the reader of a draft
or a preprint, for whom the code is in the repository.

**Never where the review is blind.** Where the journal's profile says its review is double or
triple blind (`blinding`), no link and no page is written, and the build says why. The blind
check reads each link's address for the authors' names, but an account's name on a host is
seldom a person's name, and the owner of a repository is what a blind review hides.

**Tests.** They make a repository with a bare repository as its `origin`, and never use the
network. A build with the setting on links a table and a figure to its script at the recorded
commit, and at HEAD where the recorded commit holds an older script. A script changed after it
ran, a commit not on `origin`, an unknown host and a missing remote get no link, each with its
reason on the page. A remote holding a token writes no token anywhere. A blinded build carries
no link and writes no page. With the setting off, the document is the one built before this
change. A returned document whose link paragraph a co-author deleted imports without a
finding.

**Limits, for Known gaps with the code.** A manuscript written in LaTeX places a figure with
`\mg{figure.key}`, and its document gets the page but no links; the page lists its rows in
the order TeX prints them. A figure drawn with no
record of drawing gets no link. Hosts other than the three get none. A link proves the
script, not what it imported or read.

**The order of the work.** This page first; then the records, in Python and R; then the build
output. Workstream A1 (citations by identifier) also changes `build/document.py`, and
whichever of the two build pull requests opens second merges `main` first.
