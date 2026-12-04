# The R package has a version of its own, raised when it changes (#807)

The R emitter is installed apart from the command line tool and updates when somebody installs
it again. On a real study (VigiBase, 25 November 2026) the copy installed had no `control()`,
`dataset()` or `step()`, and the agent found out when a script failed; every copy said 0.1.0.
Basile chose, on 2026-11-26, among a number raised when the package changes, a fifth version
file always equal to the other four, and a digest with no number: the first, since a fifth
file would make every R project warn at every release, though the R code had not changed, and
a digest cannot say which of two copies is the older.

DESCRIPTION's Version is the release in which `r/manuscriptguard` last changed, and the emitter
writes it into each fragment (`mg_package_version`). `src/manuscript_guard/data/r_package.json`
holds it for the tool, with a digest of the package as it was released (its files, line endings
and its own version left out). A pull request picks no number, as with the other four: it runs
`python tools/r_version.py`, which records the package as changed and waiting, by a digest of
the package as it stands, and two that change it conflict there rather than pass unseen. The
pull request that raises the toolkit's version runs `python tools/r_version.py raise`, which
gives the package that number where a change waits, and moves nothing where none does.
`tests/test_r_package.py` fails on a package that is neither the one released nor the one
recorded as waiting, and, where the commit the change is made on is there to read (CI's
`old-against-new` job, a branch off `origin/main`), on a release that leaves a change waiting,
and on a package whose number is moved to a release the toolkit had before the change, or has
not reached; a range of several releases may hold the raise of any of them, and a branch behind
its base has its older number. `raise` writes the
release being made, and refuses a number the toolkit had before the branch, where that cannot
be read, and while a merge is not committed.

G1 warns at every stage, and never fails, of results an older R emitter wrote than the one this
release has (`r-emitter-older`, one finding that names them) and of an older copy installed
(`r-package-older`), with the command that installs it again; the session-start hook says the
second once (`stale_r_notice`). A copy is found by its DESCRIPTION, in the project's `renv`
library alone where it uses renv and otherwise where R keeps its packages, and R is not run: the
check that runs at the end of every turn would start one each time. It is said only where the
analysis writes results with the package: a script R may run names it, or a fragment is its.
Its folder is named from the person's home folder. A package's README installs the toolkit by
the number of the Python fragments and the R package by its own, the newest where the fragments
name several, at the tag of that release, or the next after it where that release was passed
over and has none. Of a version that says no release, from before the package had a number or
one that does not read, it says that which release it was is not known, and gives the current
package where no fragment names a release (rounds 1 to 4 of #884: the R package's number was
given as the toolkit's, every number as a tag, and two as two commands).
