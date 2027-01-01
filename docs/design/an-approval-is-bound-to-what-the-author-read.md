# An approval is bound to what the author read

"All authors approved the final manuscript" was a sentence of the covering letter, held to nothing.
`manuscript-guard approve --as <author>` now records an author's approval in
`approvals/<author>.yaml`, one file per author, with the digest of what decides the built
document, the prose and the results, as `check` reads it to say a build is current, and the
digest of what `submit` prints in the authors' names (`front_sha256`): the title page but
for its word counts, which the manuscript decides (the title, the running title, whether
the paper is a demonstration, the authors with their degrees and equal-contribution
marks, the affiliations, the equal-contribution note, the corresponding author's block,
the ORCID iDs, the keywords), the
CRediT statement and the declarations of funding and competing interests. What none of
them prints stales no approval: a comment, a role named to sign a warning, the rest of
`paper.yaml` (the journal, whose style the document prints, is left out on purpose), and
a figure's file, whose bytes a re-render changes (Basile's choice, 2026-10-20, round 1 of
#284: a new title or an author added left every approval standing; round 1 of #355: the
whole of `authors.yaml` was held, and a role added to sign a warning staled them all).
An approval written before has no `front_sha256` and is judged by the manuscript alone. The
author is found by ORCID iD, e-mail address, full name or family name in `authors.yaml`.
`submit` warns where an author has no approval (`approval-missing`) or approved a manuscript
that has changed since (`approval-stale`). It warns and does not refuse: whether to send
without one is the corresponding author's decision, and an approval given by e-mail is still
one. An approval is a person's statement, so the hooks put to the person an agent's `approve`
and an agent's edit of a file under `approvals/`, and refuse both where the tool cannot ask.

At a terminal the author types their own name, and what is approved is the paper as it is then.
A program that shows them the paper first leaves a gap: a co-author's edit saved while they read
is approved with the rest. `approve --json` gives a `fingerprint` of the version, one digest of
the two an approval records, and `approve --agreed <fingerprint>` writes nothing where it is no
longer that one. The digests compared are the digests written. The same document says of each
author where their approval stands, which only `submit` said, once the pack was made; both read
`approvals.standing`. It also says of each built document whether it is of this version, because
the fingerprint is of the sources: an author who read a document built last week has not read what
the fingerprint stands for. A PDF does not say what it was built from, and neither does this. The
title page, the CRediT statement and the declarations are in no document before `submit` makes the
pack, and the approval is of them too, so their words are given (`front`), from the reading the
fingerprint is made of.
`--json` writes nothing and is refused with `--as`, so that no line that reads as an approval
leaves none.

The file is named by the ORCID iD, or else by the e-mail address. Two authors who give their
laboratory's address had one file: the second approval took the first one's place, and the address
given to `--as` was the first author's, whoever gave it (2027-01-01). Each now has a file of their
own, which the address and their name both name, and the address names neither. An approval given
before that is read where it is and renewed there, so that no author has two. Refusing the address
was the other way: two people may well have one, and a project that works would have stopped.

Of the built documents, only those the paper as it is makes are listed. A supplement taken out of the
paper leaves its document in the build folder, which no build renews: it was of an `earlier` version
for good, and a program waited for the newest of it before it asked an author. G1 finds that document
stale as before, and says now that it is to be moved out, where it said to build again.
