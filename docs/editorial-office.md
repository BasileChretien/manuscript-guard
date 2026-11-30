# For an editorial office

This page is for a journal's editorial office deciding whether its editors and reviewers may
check a submitted manuscript with manuscript-guard. It says what the tool does with a
manuscript, how to see that for yourself, what it costs and where it falls short. What an
editor then does with it is in [For editors and reviewers](refereeing.md).

## In short

- **No AI model.** The checks are fixed rules written as code. The same paper gives the same
  report every time, and no part of the check asks a model anything.
- **The manuscript stays on the editor's computer.** There is no account, no server and no
  upload. The check runs in the editor's browser or in a terminal on the editor's computer.
- **Only the reference list and the trial's registration can be looked up, and only when
  the editor asks.** Ticking *Check the reference list for retracted and unregistered works,
  and the trial's registration* on the page, or adding `--lookup` on the command line, asks
  the public registries (Crossref, OpenAlex, DataCite, doi.org and PubMed) whether each cited
  work exists and whether it was retracted. They are sent each DOI and PubMed ID the list
  gives, and, for an article, book, chapter or conference paper that gives neither, the words of
  its title, its first author's family name and its year, which go to Crossref, and the words of
  its title to OpenAlex where it is or may be a conference paper Crossref does not have. Each
  ClinicalTrials.gov (NCT) or ISRCTN number the paper names outside its reference list is sent to that
  registry, to show what the trial registered; an EU PAS or PROSPERO number is not sent.
  No sentence of the paper is sent.
- **Free and open source.** manuscript-guard is under the MIT licence. Nothing in it is
  paid, and it needs no subscription or key.

## Two ways to run it

**The audit page**, <https://basilechretien.github.io/manuscript-guard/audit/>, for an
editor who will not open a terminal. It reads a Word (.docx), Markdown or PDF paper, or a
LaTeX project given as a .zip or a .tar.gz; a PDF with poppler's `pdftotext` built for the
browser, which may read it otherwise than the one an office has installed
([The audit page](audit-page.md)). The page and every file it loads are plain files that
GitHub Pages serves; the paper is read inside the browser, and nothing behind the page could
receive it.

A publisher may also serve the page on its own site, with its journals' rules built in
([Hosting the audit page](hosting-the-audit-page.md)). Its code is that of the same
release's page, byte for byte, but the publisher's server serves it, not GitHub's, and the
page's rules let it send requests to that server, which it needs to load its files. Once
loaded, it sends that server nothing either. Its `files.sha256` can be compared with that of
the same release's page, and turning the network off shows that the paper is not sent.

**The command line**, `uvx manuscript-guard audit paper.pdf`, for an editor or an office
that will. It reads a PDF with the `pdftotext` installed (poppler's), and LaTeX, holds the
paper to the journal's rules (`--journal`), sorts what it found in an editor's four parts
(`--editor`) and sets a revision beside the version before it with the response letter
(`compare`). Installing it downloads the package from PyPI; running it sends nothing.

## How to see that nothing is sent

On the audit page, three ways, from the simplest:

1. **Turn the network off.** Once the page says *Ready*, unplug the cable or turn off Wi-Fi,
   then choose the paper: the check runs all the same. Only the lookups need the
   network, and they say they could not reach the registries.
2. **Press *Test the rules*,** under *Is my paper uploaded?* at the foot of the page. The
   page's own rules, which the browser enforces, allow requests only to the page's address
   and to the seven registries. The button tries eight requests those rules forbid and shows
   each one refused.
3. **Read the list.** *What did this page load and send?* lists every request the browser
   recorded, and `files.sha256` lists every file the page loads with its SHA-256. The source
   is on GitHub.

On the command line, run it with the network off: the report is the same as with it, but
for the lookups. The project's tests hold this.
[`tests/test_audit_sends_nothing.py`](../tests/test_audit_sends_nothing.py) runs the audit
with every connection refused and fails if one is tried without `--lookup`, or if the part
of the package that calls a model is loaded at all. Only `review --run` calls one: an
author's command for having their own draft read by models they choose.

What the page's rules cannot stop, so that nobody trusts them beyond it:

- A browser extension the editor installed can read any page.
- No browser rule forbids a page to follow a link, and an address can carry text. The
  page's code does neither, which anyone can read, and turning the network off covers it.
- The page is loaded from the server that serves it: GitHub's for the project's page, the
  publisher's for a copy a publisher hosts. Once loaded, it sends that server nothing, and
  the network test covers this too. A publisher could change its copy's code after building
  it; comparing its `files.sha256` with the same release's shows that.

[The audit page](audit-page.md) has the rest of how the page works.

## Policies on AI tools

Many journals forbid putting a manuscript under review into an AI tool that does not keep it
confidential. manuscript-guard asks no model, but a journal's policy may forbid any tool,
even one that runs on the editor's own computer. That is the journal's decision. Two points
bear on it:

- The report quotes the manuscript, so it is as confidential as the paper: an editor should
  not paste it into a chatbot.
- Together, what the lookups send points to the paper, and the trial's registration
  number most of all. An office that wants nothing at all to leave can ask its editors to
  leave the lookups off.

An office that allows it might say so in one sentence, for example: *Editors and reviewers
may check a manuscript with manuscript-guard's audit on their own computer, with the
reference lookups off unless the journal allows them.*

## What it checks, and how often it is wrong

It reads the paper's numbers, its words and its reference list, and, given the journal's
profile, the journal's rules. It does not judge the science. The editor's report never calls
a paper clean: a paper with no findings may still be wrong in ways the check cannot see.

Its findings are measured on real papers, where a person judged each one true or false
([how the measuring works](corpus.md)). The editor's report gives the result beside each
kind of finding, as *Right about 85% of the time on published papers*, with the number judged
and of papers, wherever ten or more were judged from three papers (as counts where all or none
were right), says *too few to rate it* where fewer were, and *Not yet measured on published
papers* where none were. A kind that is
often wrong is marked as a note rather than a warning.

## Versions, licences and help

- It is alpha: the checks still change from week to week. Each release is on PyPI, and the
  audit page is built from each release and says at its top which version it runs, with a
  link to what that release changed.
- manuscript-guard is MIT. The audit page also runs pandoc (GPL-2.0-or-later, with a link to
  its source), poppler's `pdftotext` and `pdfinfo` (GPL-2.0-only or GPL-3.0-only, with links
  to its source and to how it was built), Pyodide (MPL-2.0) and `browser_wasi_shim` (MIT or
  Apache-2.0); the page's footer links to each licence.
- Questions and faults go to the project's
  [issues](https://github.com/BasileChretien/manuscript-guard/issues). A security problem
  goes privately, as [SECURITY.md](../SECURITY.md) says.
