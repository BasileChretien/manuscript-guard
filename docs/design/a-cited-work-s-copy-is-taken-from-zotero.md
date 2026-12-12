# A cited work's copy is taken from Zotero

G7 holds a quote to a stored source, and a co-author asked whether a cited paper says what a
sentence says needs the paper. Both wanted a file under `literature/sources/` that someone
had saved by hand. The author mostly has it already: Zotero keeps the PDF or the saved page
of an item, saved from the author's own browser by the Zotero Connector or fetched by "Find
Available PDF" from an open copy or through the library's proxy. That is the author's own
access, used by the author's own tools; nothing here signs in anywhere or drives a browser.

`manuscript-guard sync-sources` asks Better BibTeX's `item.attachments` about each key the
manuscript cites, in the user's library and then in each group library, and copies what it
finds into `literature/sources/<key>.<suffix>`, the name G7 reads (`stored_files`, shared
with the gate). Better BibTeX 9.0.71 under Zotero 9.0.6 answers, as probed on 2026-10-20, a
list of `{open, path}`: `open` is the attachment's `zotero://` link, which names it by its
eight-character key, and `path` is where the file would be on this computer, or `false` for
a link to a page or an attachment with no file; null for an item with no attachment; and the
JSON-RPC error -32602 "<key> not found" for a key the library does not hold. The client
keeps that error object on the exception (`ZoteroRefused.not_found`), so a key missing from
the user's library goes on to the group libraries and any other refusal stops the command.

`path` names a file that need not be there. A library synced to fetch files as they are
needed has, for a file never opened on this computer, only Zotero's text of it: the
attachment's folder holds `.zotero-ft-cache` and nothing else. Of 193 items found by two
title searches of the author's library, 69 had a file on this computer, 32 only that text,
and 92 neither. So each attachment gives its file, where it is there and is a PDF, a saved
page or plain text, or else, where the file is not here or is an EPUB, Zotero's text of it as
`<key>.txt`, or else a reason, and the works left with no copy are listed with theirs and what
to do in Zotero. Zotero's text is not taken for a table or a citation file, here or not,
which Zotero may index too (round 2 of #361, and #364). A record entry whose file is gone
stays while it is gone (Basile, 2026-11-05; see "Out of git by default" below, which reverses
round 2 of #361 for this case). A work with a file saved under its name by hand is not
listed. The other kinds G7
reads, a table or a citation file, are not taken: attached to an item in Zotero they are a
supplement's data or the item's own reference, and G7 would read them as the work's text.

Two rules keep the command from doing harm. Two different files that would take one name,
an article and its supplement both PDFs, are neither of them copied: which one is the work's
is not guessed, and the author is told to save it. And a file is replaced only if the
command wrote it and it is as written: `literature/sources.yaml` records each file it wrote,
with the work, the SHA-256 and size of what was written, whether it is Zotero's file or
Zotero's text, Zotero's key of the attachment, and the day. A file not in the record, or
whose bytes no longer match it, is the author's, and is left as it is, as `install-skills`
leaves a folder it did not write. A file found in place with Zotero's bytes is not entered
either: the first version entered it as unchanged, and a later change in Zotero then replaced
the author's copy (round 1 of #361). Nothing is deleted. The record holds no path on anyone's
computer, and lives beside `sources/` rather than in it, so that it can be kept where the
sources are not. A record that is not one stops the command, since without it the command
cannot tell its files from the author's; deleting it makes every file the author's.

**The second item the Connector makes (#806).** The Zotero Connector, saving a work from its
publisher's page, makes a new item even where the library holds that DOI, under another
citation key and with the PDF, and the cited item still has none. So where the cited item has
no file, or the library holds no such key, and no full text of the work is stored, `sync` asks
for the other items of the user's own library for that work (`fetching.second_items`), and
files their PDF under the cited key, by the same rules. Both items are named, for the author to
merge in Zotero and keep the cited key, where they are in one library; nothing is merged or
renamed here, and where they are merged the copy is Zotero's already. A file of the cited
item's that is not on this computer, or two that differ, are the cited item's to settle, as
before (round 1 of #900: a stored copy was replaced by the second item's). A DOI can be two
works', a book's and its chapters': none is looked for where the cited work is a part of a book
or two entries have its DOI, and an item with an entry of its own or one that is a part of a
book is none. And the PDF itself has to show the work, its DOI or its title, and no other cited
work, as a PDF of the inbox does (`matching.judged`); one that does not is not taken, and its
item is not said to be one to merge. Two records' titles were compared first, and did not tell:
tags, TeX, short titles and other scripts each took one work for two or two for one (rounds 1
to 4 of #900; Basile, 2026-11-30). Better BibTeX's `item.search` is asked with a condition that
contains the DOI, which minds no case, where Zotero's "is" does, and each answer is compared as
a DOI is; probed on 9.0.77 under Zotero 10.0.8, 2026-11-30: 0.4 s at most. The group libraries
are not asked, since an item there cannot be merged with the user's and is another project's as
often as not. The package drives no browser (Basile, 2026-11-26): opening each link and saving
the work is the literature-verify skill's.

**Out of git by default.** A new project keeps `literature/sources/` out of git, and the
record in it (Basile, 2026-10-20, confirmed 2026-11-05): the copies are of paywalled papers
among others, and a public repository, or one made public later, would publish them with its
history. `init`'s `.gitignore` leaves out `literature/sources/*`, the files rather than the
folder, since git re-includes no file of an excluded folder: a line
`!literature/sources/<name>` then commits one copy, an open-access paper or an abstract. A file
saved there by hand, under a cited work's name or a name the ledger gives, is entered in the
record by each run of `sync-sources` as the author's (`from: author`, the record's second
version), with its digest as it is then, and is never replaced, whatever Zotero or the folder
hold; the entry follows the file when the author changes it. So the record is what CI has of
the folder.

A copy counts as kept out of git where the record lists it, it is not on the computer,
`paper.yaml` does not say the copies are committed (`literature: {sources_in_git: true}`), and
git says its path is ignored (Basile, 2026-11-05: `git check-ignore --stdin`, asked once for a
loaded project, with the timeout and C locale of `gates/custodian._git`;
`literature/away.py`). A tracked path is never ignored, so a project that commits its copies,
as one made before this change does, still fails a deleted copy; so does a copy git does not
ignore, one where git cannot be asked, and any copy outside a git repository. Each reader of a
copy then says that it was not checked here, a note at every stage, and still runs what needs
no copy:

- the ledger (`literature-source-not-here`): the value is counted unverifiable, and its quote
  is still held to the value, the tests in it, the whole-number mean, its length and its
  depth;
- an earlier output's values (`related-source-not-here`): each still held to its quote and
  compared with this paper's result;
- a passage, and a methods review's passage (`passage-not-here`,
  `similar-passage-not-here`): one found in a copy here passes, and one not found there whose
  work has a copy kept out of git is not checked here rather than failed, so that an abstract
  committed beside a full text out of git does not fail a passage of the full text;
- a prose quotation (`quotation-not-here`), text recycling (`earlier-output-not-compared`, its
  message naming the recorded copy), the checker page, and `passages`
  (`recorded_not_here`).

A copy neither recorded nor here fails as before (`literature-source-missing`), whose hint says
that `sync-sources` records a file saved by hand, and so does a recorded one where the record
is not one.

A record entry stays while its file is absent (Basile, 2026-11-05). Round 2 of #361 dropped
it, so that a file saved later under its name stayed the author's; with the copies out of git,
every fresh clone lacks them, and a co-author's run of `sync-sources` there emptied the record
CI reads. Now the command's copy is taken again where it is absent and its entry rewritten, and
nothing is written into the name of an absent file of the author's: the run says to get it
from whoever saved it. What round 2 of #361 guarded against becomes #364's limit across runs:
a copy the author deletes and saves again with the bytes the command wrote is taken for the
command's. The second version of the record (`manuscript-guard/sources/2`) is written from the
first; a record of a version later than this tool knows is refused with "written by a newer
version of manuscript-guard", and never with advice to delete it.

Zotero is one way to the author's own access, and a downloader is another: auto-paper-harvester
(github.com/jxtse/auto-paper-harvester) fetches each DOI from an open copy, then a publisher's
text-and-data-mining service, then the author's own signed-in Chrome, at a set pace and
without answering a CAPTCHA. manuscript-guard drives no browser and asks no such service itself: driving a browser
would be a dependency of its own, a publisher's terms are the author's to accept, and a run
that fetched too fast could have the institution blocked. Shadow libraries are out of its
scope altogether. It reads the folder such a tool writes instead: `sync-sources --from
<folder>` asks Zotero nothing, and files each PDF of the folder under the key of the cited
work whose DOI it is named for, the DOI of the work's entry in `references.bib` as G7 reads
it (`doi_of`: undressed, in lower case). The harvester, read at commit 4bcb9b5, writes
`<name>/<name>.pdf` for an open copy or a publisher's service, keeping the DOI's case and
making each run of characters a file name cannot hold one `_` (`clients._safe_identifier`,
cut at 150 characters), and `_browser_fallback/<name>.pdf` for its browser passes, in lower
case, making each run one `_` (`browser_fallback._doi_to_pdf_path`) or each character one
(`real_browser._slug`); an older version called the file in a DOI's folder `article.pdf`. Each
of the three names is tried, without regard to case, at each of those places and as
`<name>.pdf` at the top of the folder, which is how a folder saved by hand or by another tool
is read. A DOI's folder holds the harvester's supplements as well, under other names, and
they are not taken. A file that does not begin with `%PDF-` is refused and said: the
harvester checks that what it saves is a PDF, but a page saved by hand, or by another tool,
under a `.pdf` name is a sign-in or paywall page. A file named for two cited DOIs
(`10.1000/a:b` and `10.1000/a;b` are both `10.1000_a_b`) is copied for neither, and where it
differs from a file one of them alone names (`10.1000/a(b)` is `10.1000_a_b_` through Chrome)
that one is not copied either; one DOI cited under two keys is copied for each. Two PDFs of
one DOI that differ, its open copy and the browser's, are neither copied, as with Zotero. The works the folder had nothing for are listed with why: no
PDF named for the DOI, or no DOI to look for. The PDFs named for no cited DOI are counted, so
that a folder named by title, or the wrong folder, shows. The record says `from: folder` and
the DOI the file was matched by, and no path. A file one source wrote is not replaced from
the other, which is the rule that the command never writes over what it did not write,
applied between its two sources: one paper downloaded twice can differ in its bytes, where a
publisher stamps each download, and each run would otherwise put its own copy back.

A work none of these gave a full text is then looked for on the web, by default (Basile,
2026-11-06, with none of the study paper's 54 references in Zotero: "The package should
always fetch the open ones, and try to connect to the paywalled ones through the user
browser ... In the case that they are not download the abstract and ask for the pdf to the
user"). In order (`literature/fetching.py`): its open copy, at the places OpenAlex gives
(`best_oa_location`, then each open location, PDF link before landing page), then PubMed
Central through Europe PMC's PDF service by the PMCID, then arXiv by its identifier; else
`https://doi.org/<doi>` asked from this computer, which on a university's network, or through
the proxy the environment names, is the university's access, as it is for the browser; else
the PDF at the web address its entry gives (`url`), the one way a report on an agency's site,
which has no identifier, is found (Basile, 2026-12-11). Where that address is gone (HTTP 404 or
410), or no answer comes from it here (its name does not resolve, no connection is made, the
host's certificate or the proxy's tunnel is refused, none comes in the time allowed, or the
connection breaks while it is read), the Wayback Machine's latest copy of it is asked for as it was
captured (`id_`), so that the archive's frame is not kept. An address refused, as one on this
computer's network is, is never sent to the archive: a refusal says nothing of whether the
address answers (round 1 of #1053). Where the work is a web page, an `@online` entry or an
`@misc` one with no DOI, the page there is kept as `<key>.html` when its `<title>` (read in
its head), first headings or citation metadata give the work's title whole; an article's
page is a journal's page for it, and is never kept. Else its abstract, Crossref's (the
publisher's deposit) before OpenAlex's (rebuilt from an index of its words), is written as
`<key>.abstract.txt`. Any other landing page is read only for its `citation_pdf_url`, tried
once. Redirects are followed over https only (`lookup/download.py`),
at most eight, a cookie a publisher sets on the way kept in memory for the run, the size capped
at 64 MB; the User-Agent names the toolkit, and no e-mail address goes to any of these
services, `lookup`'s contact address included. An open copy's place given as `http://` is
asked as `https://`. No link is followed to this computer or its network: a host that is, or
resolves to, an address Python does not count as global (loopback, private, link-local,
carrier-grade NAT, unspecified), a multicast or reserved one, or an IPv6 site-local one, is
refused at every hop, since a publisher's redirect could otherwise set off Zotero's
connector or a router (round 1 of #565); a host written as an IPv4 number in another form
(`2130706433`, `127.1`) is judged as the address it spells, and 6to4's 2002::/16 is refused
whole; a host holding a percent escape, a user's name before `@` or a backslash, which
`urllib` reads otherwise than the check, is refused. The connection is made to the
addresses checked, so that a resolver answering it otherwise than the check (DNS rebinding)
reaches nothing unchecked. Through an https proxy the environment names, the proxy connects
and resolves the name on its own network, which is not checked, and a name that does not
resolve here is left to it. The tests' server on this machine is reached only with
`local=True`, which nothing but a test passes. A link no URL parser reads lists the work as
wanted, and the run goes on; any other fault in the search is not caught as one. A PDF is
kept only where it is the work
(`literature/matching.py`), and where the evidence is not exact it is refused rather than
guessed at: it begins with `%PDF-`; its first two pages give the work's DOI, or its title makes
up whole lines near the top of one of them, compared on letters and digits (a title running on
in a sentence is not a title), or whole pieces of laid-out lines, two or more spaces from what
is beside them, each going on in a piece under it (athlete-leakage-study A6: an arXiv
identifier or a publisher's notice from the margin, or a second column, set beside the title
hid it), or its metadata gives its DOI; its metadata names no other DOI unless it names the
work's too, and, where the work's DOI is nowhere on its first two pages, its first page names
no other (round 2 of #565: a dataset's or a comment's DOI printed beside the work's own
refused 27 of 52 real PDFs), but above the line where the work's title begins where the PDF
prints the work's DOI further on, which is then read to its end (A6: the end of the article
before it in the issue, with that article's DOI, refused a Science report); its head does not say it is a supplement, a correction or a reply, unless
the cited work's own title does; and it has at least half the pages `references.bib` gives
the work, from the publisher and from `--inbox` alike, since a first-page preview passes every
other test. A landing page, a preview, a supplement or another paper under the key would be
worse than no copy. The record says `from: open`,
`publisher` or `abstract`, the URL it was asked at (never the URL a redirect ended at, which
can carry a token), how it matched and, for an open copy, its version; it is the record's third
version, which an older manuscript-guard refuses as a newer one's. A work with a full text on
this computer is not asked about again; one with only its abstract is, at each run. The works
still wanted are listed last, each with its DOI link: a CLI cannot drive the user's own
browser, signed in through their library, so an agent with that browser (the literature-verify
skill says how) or the user saves the PDFs, and `sync-sources --inbox <folder>`
(`literature/inbox.py`) files each PDF directly in the folder whose first pages show one cited
work, by the same test; one that shows two is filed for neither. `--no-fetch` asks the web
nothing, and `--dry-run` fetches nothing.
