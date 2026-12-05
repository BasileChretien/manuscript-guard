# `check` says what it rests on, dimension by dimension

A run with no failure read as "the paper is right", and it says much less. So `check` ends
with what was checked, grouped by what it is about (`assurance.py`): computational
reproducibility (G1), numerical provenance (G2, G3, G7, G8), reporting completeness (G4, G5,
G13), methodological validity (G9, G12, G15), the data (G16), the literature (G7), the
review (G10, G11), and the language and writing (G6, G14), the last added so that every gate
is under one. For each
it prints three kinds of line, which are the three kinds of evidence the toolkit has:
`checked`, the gates that ran and what they found, with any that did not run or read
nothing; `recorded`, what somebody recorded, by whom and when (the last run of `verify`, the
panel's last round and its readers, the figure reviews, the values attested by a person);
and `not checked`, in words, what no gate decides, such as whether the design supports the
conclusion. A dimension with nothing recorded where a record is expected says so: "no review
of the design", "no run of `verify` in this checkout". There is no score and no percentage,
since a single number would be read as the verdict this is not, and the exit code is the
findings' at the project's stage, as before. It was printed text only at first, so that no
reading of the differential test moved; `check --json` now carries the same lines as
`assurance`, with the `stage` the run held the manuscript to, so that a report kept apart from
its run, a CI job's artefact, says both ("A paper's repository runs the check in GitHub
Actions").

`verify` now records its last full run in the build folder (`build/verify.json`): when, how
many values it reproduced of how many, and a digest of the results fragments it re-ran. A
software version found other on the re-run is among the values and not among those
reproduced, in the record as in what `verify` prints (round 2 of #306).
`check` says that run, and says the results have changed since where they have. A run of
some scripts only (`--only`) is not recorded, since it did not re-run the analysis. The
folder is not committed, so a fresh checkout says `verify` has not run in it, which is true.
