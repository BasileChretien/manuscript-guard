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

**A name is looked up in the list, never joined to a folder.** Whatever a request says, the file
opened is one the engine listed itself. So `..`, a whole path, a name in another case and Windows'
names for a stream of a file are all refused in one place. The list leaves out a file that a link
takes out of the text's folder. The folder itself may be a link: an author who keeps the text in a
clone of its own links it there.

**A file the analysis writes is not the paper's own text.** What is typed in it is lost at the next
run. No record says which text files a script writes, so the scripts are read: one that names a
file of the text, in quotes and not to read it, is taken to write it. `main.md` and `main.tex` are
always the author's. The file is listed apart with the script's name, so the person is told where
to change it.
