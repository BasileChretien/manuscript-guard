# A large input that has not changed is not read again before submission (#809)

`check` took over two minutes on a real study (VigiBase, 25 and 26 November 2026): its fragments
declare about 7 GB of parquet files on another drive, and G1 read every one on every run, beside
the analyses reading them. #816 made that once a run, in blocks; it was still 7 GB each time.
Basile chose, on 2026-11-26, among a cache by size and time, the same for inputs outside the
project only, and none: the cache, with everything read again at submission.

`build/.cache/digests.json` holds the digests of each declared input of a mebibyte or more, under
its path, with its size and the time it was last written in nanoseconds (`digest_cache.py`). A
run that may answer from it reads such a file only where one of the three differs. Those are
`check` before submission, `next` and the line the hooks print, and each asks for it
(`_gate_run(cached=True)`): a caller that does not ask reads everything, so that `build`,
`submit`, `package`, `deposit` and `verify` do, and so does any run held to the submission stage,
by `--submission`, by `--stage` or by `paper.yaml` where neither is given, and any run with `CI`
set, where a workflow may restore `build/`
from another run. What a paper is sent on never rests on a digest kept from before.

What a gate reads as an input is kept: one an analysis declares, an output `harvest` took in and
a site's receipt of one, held-out data the plan names, a file of a related paper's snapshot. What
it reads as a script, a lockfile or a results file never is: those digests say what the code is
and what was emitted, and reading them costs nothing. Nor is a small input, which is why most projects keep no cache at all. A file written less than two seconds before it
was read is not kept, nor one dated ahead of the clock or changed while it was read: one
rewritten to the same size within a tick of the clock that stamps it would look unchanged, as
git's index has it, and two seconds is FAT's tick. The cache is dropped by another release,
whose digests may be taken another way, is written whole and then put in place, at most once a
second while a run reads, since a hook is stopped at its limit and finds the next time what it
had read, its last second aside (one file that takes longer than the limit alone waits for a
`check`), and holds at the end of a run that read one the files it asked about and no other. A file that does not read, or a folder that cannot be
written to, is as no cache. The write hook refuses an edit of it, as of anything in `build/`.
