# A save through `serve` is held to what was read, and to the paper's text

The desktop app's release 0.2 has a page where the paper is written. Its design gives the reading
and the saving to the engine: the app gives the text and the digest back, and nothing more. So
`serve` lists the files of the text, reads one and saves one (`serve/texts.py`, docs/serve.md).

**The digest of the bytes, not the time of the file.** A co-author's version brought by OneDrive
can have any time, and two saves can fall in one tick of the clock. Where the digest differs, the
answer has that of what is there and writes nothing, so the front end can show both texts. The file
is compared again right before it is put in place, as for every command that writes the text ("The
text is written only where it is still the one that was read").

**The engine keeps the line endings, not the editor.** An editor holds lines, and gives each the
same ending when it writes. In a file whose endings are mixed, as one edited on two systems is, a
save would then change lines nobody touched, and a co-author would see them all as changed. So the
text goes out with one ending, and comes back so. `as_saved` finds which lines of the file are
still there, by comparing the two as `diff` does, and gives each what it had. Nearly every file has
one ending, and there nothing is compared. **Rejected: giving the front end the bytes as they are**,
which leaves this to each front end.

**A save waits for a job that writes the text, and for no other.** The jobs are `bind` and `import`
with `apply`, and `setup apply` (`declared.WRITES_TEXT`). A check only reads: a file saved while it
runs is read as it was or as it is, and a check may take minutes. Were a save let in during an
import, the import would refuse at its end, for a line that could have waited a moment. After the
job, the save is held to the file as the job left it, so it is refused where the job changed that
file, and the person sees what the import brought. **Rejected: refusing the save with `BUSY`**: a
person who types would be shown an error for a wait of seconds.

**A text is compared before it is in a file.** A change an assistant proposes is shown to the
person with what it does to the bindings, the citations and the numbers, and they take it or leave
it. `manuscript-guard reworded` compares two files, so the proposal would first have to be written
into the paper, or beside it. `text/reworded` gives the text itself, and `reworded.of_a_text` compares
it with its file, held to the digest as a save is. The findings are the command's own. A LaTeX file is
refused there, in the function and not in the command alone: read as Markdown, a text that lost
`\mg{results.n}` would be said to be only reworded. **Rejected: writing the proposal to a file of the
engine's**, which a crash would leave in the paper's folder.

**A name is looked up in the list, never joined to a folder.** Whatever a request says, the file
opened is one the engine listed itself. So `..`, a whole path, a name in another case and Windows'
names for a stream of a file are all refused in one place. The list leaves out a file that a link
takes out of the text's folder. The folder itself may be a link: an author who keeps the text in a
clone of its own links it there.

**A file the analysis is seen to write is not the paper's own text.** What is typed in it is lost
at the next run. No record says which text files a script writes, so the scripts are read
(`serve/script_files.py`). The two mistakes do not cost the same. A file wrongly closed keeps an
author out of their own text, and a file wrongly said to be free loses what they type. So the file
is closed on one exact form only: a statement of the script itself, in no function, condition or
loop, that writes the file anew and gives its whole path in one string,
`writeLines(tab, "manuscript/S1.md")`, in a script that names the file nowhere else. One that names
it twice may fill a number into the authors' own text, read and written back, and its next run keeps
what was typed (round 3 of #1291). Python is read by its own parser, and R by whole lines. The file
is then listed apart with the script's name, so the person is told where to change it. In
every other case where a script holds the file's name, or copies files and names its folder, the
file is theirs to edit and the script is given beside it for the front end to say. A script that
only reads the file is given too: a sentence too many costs less than the text. `main.md` and
`main.tex` are always the author's.

**Rejected: taking each script that names the file for one that writes it**, as it was first done.
`open("S1.md")`, which reads, and `results/methods.md`, another file, each kept an author out of
their own text (round 1 of #1291). **Rejected: working out what each call does with the name**, as
it was done next. It took a copy made of the file, `BACKUP / "manuscript" / "methods.md"`, for the
file, and code put between triple quotes for code, and said nothing of a script whose string ran
over two lines (round 2).

**What is looked through has a limit, and `serve` still looks by itself.** The text is listed inside
`serve`, in a thread, and nothing can stop a thread. A paper from somebody else can make that look
endless: a text folder set to a whole disk, a link to a device, a `paper.yaml` of ten lines whose
aliases repeat each other into a hundred million values. So a look goes through so many files and
folders and so many bytes, and past that says which folder is too large and what to do. The numbers
are far above what a paper holds, since a refusal keeps a person out of their text. Only the files
of the paper's own format are counted: with both formats together, a LaTeX paper at the root of its
project was refused for the README of each package in the `node_modules` beside it (the review of
this change). The scripts are the exception: a project's notebooks can hold more than the 100 MB
that are read, so the largest are left, nothing is refused, and the answer says how many were left
and names the largest (`unread`).
That mostly costs a name beside a file, since only a script of under 200,000 characters can close
one. Each script is searched for the name of each file, so the
two are limited together as well, and so are the places where a name stands and what is parsed:
limits on each alone left a look of hours (the security readings of this change). These are counts
and no clock, so that a slow computer lists what a fast one does. **Rejected: a process for each request, stopped at a time limit**, as a job has. It
starts in a second or more, and a person who opens a file would wait for it each time. The bound on
aliases is in `read_structured` (`contracts/_schema.py`), which reads `paper.yaml` here and for
`check`. Where YAML's parser is called by itself, for the data dictionary or in a hook for instance,
there is none (Known gaps).

**The parser is given room, and the depth of a script is not guessed.** Before Python 3.12, on
Windows, a script nested some thirty thousand levels deep ends the process that parses it. #1291
counted the signs of the whole script and refused one with many, so a script of a few thousand lines
was not parsed, which `check` could not have taken: it finds the steps of the analysis there.
**Rejected: working out from the script's words how deep it goes.** The first form of this change did,
by its tokens, and the same reading of it found five kinds of code that measured nothing and ended the
process. No level of a chain is made without a sign of its own, so `python_source.py` parses a script
in a thread whose stack holds as many levels as it has signs, 256 bytes for each where one takes 80 at
most, and then counts the levels of the tree it has. They are counted on every Python: 3.12 and 3.13
stop at a depth of their own, and 3.14 only where the stack of its thread is full, so that it read
what the others refused. What nests by a word, as `not not …`, the parser
counts itself, but afresh for each f-string in another, four at most, and the stack holds those
besides. One form is refused before it is parsed, on every Python: a name of over a hundred parts,
`import a.b.c…`, which the parser joins anew at each dot, ten gigabytes for a script of the length
`serve` reads.

**No main file, no format, and the text is still there.** A paper is read as LaTeX where `main.tex`
has its `\documentclass` and as Markdown elsewhere. A person may save `main.tex` with that line half
typed, and the paper was then a Markdown one, with no file they could save, so that they could not
put the line back. Where no main file says which it is, the files of both are the text.

**A paper is one, whichever of its folders a request names.** A front end may give the project's
folder or one in it. A save waits by the folder that holds `paper.yaml`.
