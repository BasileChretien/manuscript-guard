# The digest chain did not survive a checkout

`.gitattributes` normalises what git stores. The digests were taken over what sits on disk.
Between those two facts, a project whose analysis writes CSVs on Windows recorded CRLF digests
for every declared input, and a fresh clone — on any platform, including the one the digests
were computed on — mismatched all of them.

Measured on the project that found it: **0 failing in the author's working copy, 35 failing in
a clone of the same commit**, every one of them `input-changed` on a file nobody had touched.
The `.gitattributes` had been added to prevent exactly this, and its comment records the
symptom it was written for. It made the input case certain instead, because it fixed the half
of the problem that was visible from inside the repository.

The fix is the one `source_digest` already applied to scripts, extended to the data an analysis
READS: hash the content, not the line endings, for suffixes where a line ending is formatting
(`.csv .tsv .json .yaml .md .bib` and the rest of `_DATA_SUFFIXES`). Everything else stays
byte-exact, because in a `.xlsx` or a `.zip` a CR is content.

Three decisions worth recording:

- **The fragment's own digest is still byte-exact, and must stay that way.** It is a
  cross-language contract — an R-written fragment and a Python-written one have to describe the
  same file the same way — and "hash the bytes you just wrote" is the only operation meaning
  the same thing in every language. An input is different: nobody reproduces it, they check it
  has not changed.
- **Checking tries the file's actual bytes first, then every canonical spelling.** The first
  version tried only the canonical three — all-LF, all-CRLF, all-CR — and that was a
  regression, not a fix: a file with MIXED endings, which is what you get from appending CRLF
  rows to an LF header, matches none of them, so untouched inputs that had been passing began
  to fail. Including the raw bytes makes the old behaviour a floor: nothing that passed before
  can fail now. A file whose *content* changed matches no candidate.

- **The suffix list is narrower than it first was, and the boundary is a judgement.**
  Normalisation rewrites every CR in the stream, not only the ones ending lines, so any format
  that can carry a CR *inside a value* would collide two different contents. `.sql` and `.txt`
  were listed and were removed on that ground — a verified collision between two INSERT
  statements settled the first. The same argument applies to `.csv`, whose quoted fields can
  contain a bare CR, and `.csv` stays: it is the format the entire problem is about, and
  excluding it would leave the gate broken for the ordinary case. That asymmetry is recorded
  rather than hidden.

- **UTF-16 with a BOM is never normalised.** There 0x0D and 0x0A appear as bytes of ordinary
  characters, so rewriting them corrupts text rather than reformatting it: U+340D and U+340A
  become the same file. A BOM settles it cheaply; without one, see Known gaps. Excel's
  "Unicode Text" export and many Japanese-Windows CSV exports are UTF-16, so this is in the
  path of the projects the toolkit is for.
- **Both emitters moved together, and there is now a test that says so.** `mg_input_digest`
  mirrors `input_digest`. There was no such test when this first shipped, and the R side
  consequently crashed on any text-suffixed file containing a NUL byte — it converted to a
  string before normalising, which R refuses — so a UTF-16 CSV that `digest::digest(file=)`
  had handled fine died inside the emitter. It now works on raw vectors. Ten cases,
  including embedded NULs, UTF-16 and the byte-exact `.txt` and `.sql`, are asserted
  byte-identical across the two languages.
