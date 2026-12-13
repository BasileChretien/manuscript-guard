# A source's text is read once, and the last check is kept for the hooks (athlete-leakage-study A9)

The session start of athlete-leakage-study said that the check "did not finish in 45 s", and
nothing more. Timed under a profiler on a copy of the project, `gate_run(cached=True)` took
160 s the first time and 94 s the next, on a machine under load. The 129,000 files under
`data/` played no part. Of the 94 s, 32 went to `pdftotext` reading the text of the 36 stored
PDFs that G7 holds the passages to, about a second each, on every run. Basile chose, on 2026-12-11, both a cache of
that text and a line giving the last check that finished, over either alone.

## The text of a stored PDF

`literature.sources._read_pdf` is where every gate gets a PDF's text, laid out or in reading
order. In a run that may answer from what was kept (`check` before submission, `next` and the
line the hooks print, as for the digests of large inputs), it answers from
`build/.cache/texts/` (`text_cache.py`). The folder holds one file for each PDF and each way of
reading it, named by the SHA-256 of the PDF's bytes, with the text and the reader that gave it:
the `pdftotext` on PATH by its path, size and time, or the version of pypdf where there is no
`pdftotext`. A PDF whose bytes differ is read again, and so is every PDF once the reader
differs or another release wrote the folder. Where `pdftotext` is there and gives nothing to
use, pypdf's text is used and not kept, so that the next run asks `pdftotext` again; a scan
with no text layer is read on every run, which costs little.

Each text is written as it is read, whole and then put in place, since a hook is stopped at
its limit and the next one finds what it read. A run that ends takes away the texts it did not
ask for, and what a stopped run left half written, and nothing else in the folder. Everything
a paper is sent on reads its sources again: `check` at submission, `build`, `submit`,
`package`, `deposit`, `verify`, and any run with `CI` set. A text kept is trusted until then,
an edit of the file included (Known gaps); the write hook keeps an agent from `build/`.

## The last check that finished

Each `check`, and each status line of the hooks, that finishes, outside CI, writes its stage,
how many findings failed and warned, and when it finished, to `build/.cache/last-check.json`
(`last_check.py`), in the build folder `paths:` in paper.yaml names. `next` writes no record
of a check (`tests/test_guide.py` holds it to that), so it keeps none. When the session start or
the end of a turn stops waiting for the gates, the line says that where the project stands now
is not known, then where the last check that finished left it, at what time on what day in the
computer's own time, and to run `manuscript-guard check`. A record that does not read, or that
another form of it wrote, gives no sentence, and the line is as it was before. The hook loads
the project's paper.yaml to find the folder, after the time it gave the gates.

Nothing else reads the record: it is what a check said, not a check, and `next` and `submit`
run their own.
