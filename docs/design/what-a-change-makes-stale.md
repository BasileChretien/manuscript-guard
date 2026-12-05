# What a change makes stale

The digests the gates record already form a graph, and each gate reads one edge of it: G1 an
analysis script and its declared inputs to a results file; the bindings a results key to the
sentences and table placements that quote it; G3 the results to the figure scripts that read
them, and their render records to the figures drawn; G9 a marked step to the Methods
paragraph that points at it; G10 a figure to its review; G11 the manuscript's files to the
panel readings that read them; the co-author's answers to the items whose sentences they
judged. Nothing showed the whole chain, so "I changed the cohort definition: what now has to
be run again, read again or signed again?" had no answer in one place.

`manuscript-guard impact <file>` walks it from a file and prints every dependant, with
`--json` for a machine; with no file it takes the files changed since a commit (`--since`,
HEAD by default) and the files git does not track yet; a file moved is listed under both its
names, since what named the old one is stale too. A folder is refused, and so is a name that
is no file and that no record names, a slip of the keyboard; a file deleted that a record
still names is answered. It is derived only: it keeps no record
of its own, so it cannot go stale, and nobody fills it in. It says what depends on a file,
not whether the dependant has changed; that is the gates' once the analysis has run again.
