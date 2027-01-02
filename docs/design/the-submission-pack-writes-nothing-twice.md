# The submission pack writes nothing twice

Everything a journal asks for is already recorded in the project. The covering letter is a text of
its own ([A covering letter is begun with what is on
record](a-covering-letter-is-begun-with-what-is-on-record.md)); `authors.yaml` becomes the title page, the CRediT statement and the declarations; the
reporting completion file is copied as it stands; the build produces the document. Nothing
is transcribed, so the title page cannot list an author who left two revisions ago and the
funding statement cannot contradict the acknowledgements.

Two places where the generator says something rather than papering over it. An author with
no CRediT roles produces a statement saying so, because most journals now require them. An
author whose `competing_interests` field is empty is listed as having made **no
declaration** — an empty field is not a declaration of none, and journals ask per author.

The manifest records every file with its sha256, because six months later "which version
did the journal actually get" has no reliable answer otherwise. It also says what made the
pack: the version of manuscript-guard that checked it (`checked_with`), so that a later fix
can say which packs to check again; the project's commit, and whether anything in the
project's folder outside `build/` differed from it (`tree`, each file of a folder git
has not been given counted, round 1 of #250); the day the journal's profile
and each reporting checklist were read from their sources; and every review finding a
person chose to leave as it was, with the reason and who decided (`overrides`, from
`overridden` and `overridden_by` in the review records). Where a record names nobody,
the manifest says "not recorded". `git` is asked twice, the commit and the state of the
folder, and given 30 seconds each time, with its file system monitor off; a project
outside git says so.

The abstract goes in as `abstract.txt` as well, for the box every submission system has for
it: the section headed "Abstract" with every binding filled in by the value the build
prints, as pandoc writes plain text, up to its keywords. Pasted from the .docx, it carried
whatever Word and the clipboard made of its emphasis and its line breaks; this is the
checked numbers and nothing else. An abstract that pandoc reads as holding a citation, a
footnote, an image, a table or a figure gets no `abstract.txt`, and `submit` says so: the
build formats a citation in the journal's style, or as a live Zotero field, and plain text
written another way would not be what the document says. The main text is read whole
through pandoc's own tree, so that a footnote defined at its end is a footnote, and the
abstract is written only where everything in it is words, their emphasis, quotation marks,
a link that shows its own address, and sub- and superscripts plain text can carry: digits
and signs are kept as Unicode scripts, a subscript label ("C~max~") and an ordinal's
superscript ("2^nd^") are written as their letters, and any other (`2^k^`, `e^x^`) leaves
the abstract out, since written flat it would be another number; anything else, and a
keywords label inside a paragraph, leaves it out with the reason. Two drafts that read the
source by pattern each missed a form of citation or footnote, or cut a sentence that
mentioned keywords, and a draft that read the abstract alone missed a footnote defined
below it.

The pack refuses to assemble while `check --submission` fails. That is what the check is
for.

The main document goes in a format the journal takes. Royal Society Open Science says
"Please submit a PDF as your main document", and the pack offered the .docx the build makes:
a profile had no field to say it, and the paper that found it could only list the rule under
`manual:`. A profile now says it as `submission: {main_document: [pdf]}`, the formats the
journal takes (pdf, docx, doc, rtf, odt, and tex for the LaTeX source), quoted under
`quotes.submission.main_document` and held to the stored page as every rule is; each format
must be named in the quote ("PDF", "Word", ".docx", "Rich Text Format", "OpenDocument",
"LaTeX"), or G4 fails `journal-format-not-in-quote` from internal review, since `[docx]`
quoted as RSOS's sentence would silence the warning below (round 1 of #724). The manifest
records the main document, its formats (a .docx; or a PDF and, where latex/ holds the
source, tex), and, where the profile says, what the journal takes and whether the pack meets
it. Where it does not, `submit` says so with the pack and `journal-checklist.md` carries it
under a heading of its own, "The main document", beside "The rules no check holds" (the
page's title is the rules to check before sending), written even where the profile has no
`manual:` rule, each with how to make the one the journal takes: `submit --latex` for a
Markdown paper's PDF or LaTeX source, or the .docx saved as PDF from Word once its
citations are refreshed, where the journal takes a PDF; `submit` without `--latex` where it
takes Word; and at a revision, that the LaTeX route packs no marked-up copy. `submit` does
not take the LaTeX route by itself: it needs a TeX installation, packs no marked-up Word copy
at a revision, and is the author's choice of document. G4 says it too,
`main-document-format`: a warning at submission, a note before. It reads the pack on disk,
as its manifest records it, a pack for another journal set aside, and predicts the pack
`submit` will make where there is none. The pack on disk is the last one made, and G4 runs
before `submit` replaces it, so the next `submit` by the other route (`--latex` or not) packs
another: that pack's own note then says what it holds, and the hint says so. A warning, as a
figure in a format the journal does not take is (`figure-format`), and not a failure: the
pack refuses while the check fails, and `submit --latex`, which makes the PDF, runs the same
check, so a failure would refuse the remedy with the fault.

The pack is of the paper as it was when `submit` made it. A word changed afterwards, `check
--stage submission` named the document in `build/` and said nothing of the pack, which is what the
journal receives (2026-12-30). The manifest now says what the pack is of, part by part, as it was
before the documents were built: a change made meanwhile may be in them or not, and the pack is then
said to be old. G1 holds each part to what `submit` would pack now, and names each that differs
(`pack-stale`): the manuscript's text, each file by its place, with the packages, classes and styles
of the author's own that a LaTeX paper is set with; the values and tables it places; the entries of the
works it cites; the figures' alternative texts; what is printed in the authors' names; the journal's
name; the covering letter; and each picture, reporting record and answer to the reviewers. A picture
placed from another folder than `figures/`, as `init --from` places a Word file's, is in the paper and
nowhere else in the pack, so the manifest lists it apart, under `pictures`.

A value is held as it prints, and not by the file that holds it. The digest a build is stamped with
takes the results and the ledger byte for byte, which is right where a rebuild costs nothing, and
only the values of `attested.yaml` as they print. Of a pack it said that the paper had changed after
the same script had run on the same data, because the results file gives the time of the run, and
after `record value` had filed a value for a sentence not yet written (round 1 of #1357). Each part
is named for what the paper prints, "the values it prints", and not for a result that has changed: a
sentence taken out takes its value with it, and no result has changed (its round 2).

`submit --document` packs a document as it came back, and builds none. Where the document's own stamp
says that it was built from other sources than there are, the manifest gives that stamp in the place of
the text's parts (`built_from_sha256`), and `check` says so from then on. What to do is then `import`,
which takes the co-author's edits into the manuscript, and `submit` after it. A document built before
the stamp held the values of `attested.yaml` is held to the rest (`stamp_holds`): `check` said that it
was of other sources where nothing had changed, and again each time it was packed (round 2 of #1389).
The stamp says nothing of a picture, and Known gaps has it.

The supplement and the boxes beside that document are packed with it, and each may be of another
build. An old supplement went with a document of the paper as it is, and the pack was said to be
current (the review of #1394). So each Word document packed beside the main one is held to its own
record, and the manifest lists those that what it says of the paper is not true of (`beside`), with
what each was built from. Where that alone is wrong, what to do is to put the one `build` makes in its
place, and not to take the document's edits into the manuscript.

A warning at submission, not a failure: `submit` refuses while a check fails, and it is what makes the
pack again. A note at an earlier stage, and once a revision is opened: the pack is then the one the
journal has, and the paper is to change.

`submit --json` gives a program what `submit` prints: the pack file by file, each with what it is;
what is not in it and why; what is left for a person; and why no pack was made. The build inside it
is recorded as `build --json` records one (`build_told`), and the rest beside it (`submit_told`), each
told where it is printed. The checks run before the pack is made, and read the one on disk: what they
found of it is not said of the one that takes its place.

`submit --made` says which pack is there, and makes none. The desktop app's page went by its own last
run, and called "done" a pack deleted since, or made again at a terminal with `--skip-checks`
(2027-01-01). Only the folder can say, so the manifest is taken away before anything else in it and
written last: files with no manifest are a part of a pack, whatever stopped `submit`. Where it did stop
after the earlier pack had gone, it said why and not that the pack was gone; now it says both
(`emptied`). A document of the pack that Word has open, as while its citations are refreshed, stops it
before anything is taken away: Windows keeps that file, and had let the others go. What has changed in the paper is G1's to say, here as in
`check`, and a part that the manifest does not give, as an earlier version wrote it, is named as not
compared: silence about it read as "nothing has changed". The manifest gives each file's kind, which
`submit --json` alone knew.

`submit` sets aside what G1 finds stale of the Word documents it writes itself, as `build` does. It
refused them, so that every change to the paper needed a `build` before the `submit` that builds the
same documents. A stale document it does not write still stops it.
