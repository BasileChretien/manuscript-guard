# A typed RRID is looked up once, and the answer kept

A Research Resource Identifier names an antibody, a cell line, an organism, a plasmid or a
tool, and a paper cites one as "RRID:AB_2298772". An RRID mistyped points the reader at
another resource or at nothing, and a cell line cited by its RRID may be one Cellosaurus has
long recorded as contaminated or misidentified. Basile decided on 2026-11-12 that only the
RRIDs a manuscript types are checked: a resource named with none is not looked for, since a
check for presence would have to guess which nouns are resources.

**The reading.** `rrids.typed` reads "RRID:" in capitals, a space, a no-break space, a line
break or nothing after the colon, then the accession: the authority's prefix and what it
issued, its parts joined by `_`, `:`, `.` (before a digit only) or `-`, each joining mark
followed by a letter or a digit, so that the full stop, comma, colon, semicolon or bracket
after it is left out, and a hyphen before a word of four small letters or more, with no `:`,
`_` or `-` after it, ending it ("RRID:CVCL_0030-derived cells"); or a
single part of letters then digits (`SAMN12345678`). The form is written from the resolver's
syntax, identifiers.org's `^RRID:[a-zA-Z]+.+$` for the namespace `rrid`, and from the forms
its authorities issue (`AB_`, `CVCL_`, `SCR_`, `IMSR_JAX:`, `Addgene_`, `MGI:`,
`ZFIN_ZDB-GENO-…`, `BDSC_`, `WB-STRAIN:`, `MMRRC_…-UCD`, `nif-0000-…`, `NXR_0.0005`,
`SAMN…`; round 1 of #658 added the last two and the hyphen's rule). The accession is kept in
the case it is written. Both documents are read,
Markdown as `masking.mask` leaves it with its code spans blanked too, LaTeX as its reader
masks it with each `\verb` and `\texttt` blanked and `AB\_1` read as `AB_1`, a table's cells
included. The generated inputs hold an RRID of every form, gap, trailing mark and case in
both documents, and an RRID in a comment and in code in each, in Markdown and as its LaTeX
twin (`tests/generated.py`, `rrid_papers`).

**The lookup.** `manuscript-guard lookup --resources` asks the RRID resolver,
`https://scicrunch.org/resolver/RRID:<accession>.json`, once for each RRID, and Cellosaurus,
`https://api.cellosaurus.org/cell-line/<CVCL_…>?format=json&fields=ac,id,cc`, for a cell line.
Neither needs a key; Cellosaurus's data are CC BY 4.0, and RRIDs.org states no licence for the
resolver's answers but that the identifiers are free to use. The shapes, read on 2026-11-12:
the resolver answers HTTP 200 with `hits.total`, a number, and `hits.hits[]._source` with
`item.name`, `item.types[].name` and `rrid.curie` and `rrid.properCitation`, several hits for
one RRID where several vendors sell it (two for RRID:AB_2298772, thirty for RRID:CVCL_0030);
one it does not know is HTTP 404. Cellosaurus answers `Cellosaurus.cell-line-list[]`, each
line with `accession-list`, `name-list` and `comment-list[]` of `category` and `value`, a
problematic line with a comment of category "Problematic cell line" ("Contaminated. Shown to
be a HeLa derivative ..." for KB, CVCL_0372); an accession it does not have is HTTP 404. The
record, `literature/rrids/<accession>.yaml` (`rrid.schema.json`), keeps the RRID as written,
the day, whether the resolver knew it, its `total` and up to fifty of its records (name,
types, proper citation), Cellosaurus's line, name and problems with its licence, and an
`answers_sha256`. An outage, a timeout, a 429 or an answer of another shape records nothing
for that RRID, and the command says so and exits 1: an RRID the resolver did not answer for is
never written down as unknown. Each request has the lookup's time limit, at most one a second
goes to each host, and the RRID is the whole of what is sent, with a User-Agent of
"manuscript-guard/<version>".

**The findings**, G7's, each at the first place the RRID is typed and a warning at every stage,
as G7's `lookup-missing` is: `rrid-not-looked-up` (no record, which is also what an outage
leaves), `rrid-unresolved` (the resolver does not know it) and `cell-line-problematic`
(Cellosaurus's comment quoted). A record changed by hand, or one that is another RRID's, is
not read and is said (`rrid-record-edited`, `rrid-record-misfiled`, warnings); one that is no
record fails as every contract does. A record of an RRID the manuscript no longer types is not
read. `next` sends the three to `methods-writer`, with `lookup --resources`.
