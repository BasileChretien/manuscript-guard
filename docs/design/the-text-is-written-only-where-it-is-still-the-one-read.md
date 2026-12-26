# The text is written only where it is still the one that was read

Three commands write in the paper's own text: `bind --apply` puts bindings in the place of typed
numbers and pointers, `import --apply` brings a co-author's rewordings and moves back, and
`setup apply` puts the title in the manuscript's header, and the authors in `authors.yaml`. Each
reads the text, works, and writes, and an author may save the same file in an editor in between: an
import takes as long as two builds, and `setup` asks the machine which programs it has. `bind` and `import` had taken the
places of what they replace at the start, and wrote at those places into the file as it was at the
end. A line saved in between was cut in two, "The report{{results.param.alpha}}ve a value of
0.05", and nothing said so. `setup` wrote its own copy over the save (found by the review of the
desktop app's design for its release 0.2, on 2026-12-26, which has an editor of its own).

**What is found is kept, and compared.** Before a command reads anything of the text, it takes
every file of it (`text_files.TextFiles.of`): the Markdown or LaTeX files the gates read, the
supplement's with them, and the packages and classes beside a LaTeX paper. It writes through what
it took. Where one of these files is no longer as it was found, or is gone, nothing is written,
the command names the file, says to run it again, and ends with 2 (`setup apply` with 1, as for
all it refuses). All of them count and not only
those to be written: a paragraph is matched, and a number judged, by what the whole text says. An
import that is refused so files none of the document's own comments either, and records no answer to
a suggestion: run again, it does all of it. A reply to a comment on a reference is filed before the
text is looked at, whatever becomes of the edits, and once however often the import is run.

**What `setup` judges is what it writes over.** It fills in `paper.yaml` where a setting is missing
and `authors.yaml` where it is still the one `init` made, so both are taken before they are judged,
and an author who fills one in meanwhile keeps it. The two are written with the title in the
manuscript's header, all three or none: with `paper.yaml` written first and the header then
refused, the title stood in the settings alone, the next run took it as given, and the manuscript
kept its placeholder for good (round 1 of #1290). In a project under way, one that cannot be
written is refused before a repository is made or anything else is: the three are written first,
and `git`, which may take seconds, is run after them. In a new project the authors are in
`authors.yaml` from the start, since `init` writes the file with them: filled in after it, over
the names of a Word paper's byline, they were dropped by a second run, which found the file begun.
Only what `init` says it made is taken as its own, and a file that somebody saved before it is
theirs (round 2 of #1290).

**All of it is written, or none.** Each new text is written in full beside its file, then each is
put in its place by a rename, as `set` writes `paper.yaml` ("One setting is written, and the file
kept"). So whoever reads a file sees the old text or the new one, never half of one. Right before a
file is put in its place it is compared once more. Windows replaces no file that another program
holds open, and OneDrive or a virus scanner opens each for a moment, so the rename is tried five
times over a fifth of a second. Where a file cannot be written, those written before it are put
back as they were, but for one that somebody has saved since, which is named. The file beside
begins with a dot, so that no reader of the folder takes it for text, and has the old file's mode.

A file its owner made read-only is refused in words, on every system: a POSIX system would let a
rename replace it. So is one with a second hard link, which would keep the old text. A symbolic
link stays one, and the file it leads to is written.
