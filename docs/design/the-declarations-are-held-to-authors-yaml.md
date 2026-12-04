# The declarations are held to authors.yaml

`authors.yaml` records, per author, the grants (`funding`), the competing interests
(`competing_interests`) and the CRediT roles (`credit`), and the ethics lead's approval
reference (`roles.ethics_lead.approval`). `submit` writes declarations from them, as files
of their own. Nothing held the manuscript's own Funding, Competing interests, Ethics and
Author contributions text to them, so a paper could say "This work received no funding"
while the record listed a grant, and every gate passed. Commercial checkers look only for
the heading. Basile set the scope and the funding rule; the check is G4's, since G4 is the
gate of the statements a journal asks for, and one of its own (`gates/disclosures.py`),
placed beside the AI-use check, since it runs with no journal chosen.

## Where each statement is

A statement is the section under a heading that names its kind, or a paragraph that opens
with a label that does ("**Funding:** ...", "Competing interests: ..."), in the main text
or the supplement. The headings are in `data/disclosures.yaml`, each with where its forms
come from, starting from the patterns of the journal template's required statements:

- funding: Funding, Sources of funding, Financial support, Grants, Role of the funding
  source, and the Acknowledgements, where funding often stands;
- competing interests: Competing interests, Conflict(s) of interest, Declaration of
  (competing) interests, Duality of interest, Disclosures;
- ethics: a heading with "ethics", "ethical", "institutional review" or "IRB", a
  Declarations section, and the Methods, by the test G9 reads them by;
- author contributions: Author(s') contributions, Contributors, CRediT author statement,
  CRediT authorship contribution statement, CRediT statement, CRediT roles, Authorship, and
  "CRediT" alone; not "Image credit", "Photo credit" or "Picture credit".

A heading is read by its words, its number taken off ("6.", "6.1", "VI."). A label alone
in its paragraph, as a conversion from Word writes "**Funding**", heads the paragraphs
after it, up to the next heading, the next label of a statement, or the next label alone
of whatever kind ("**References**", "References:"); a plain lead-in line, the first after
the label, that names no statement ("The authors contributed as follows:"), ends nothing. A section holds only its own statement: it ends at a
heading or a label inside it that opens a statement of another kind, so "# Competing
interests" over "## Author contributions" does not read the contributions as interests.
A CRediT role written first ("Funding acquisition: AE.", as PLOS writes them) and an item
of the ICMJE form ("Grants or contracts from any entity: ...") are labels of no statement:
they open none and end none, though their words name funding (round 2 of #653). A
Declarations section's parts are read by their own headings
and labels. Comments and fenced listings are blanked first, as G4 reads every required
statement. A LaTeX
manuscript is read in its printed view, which writes each sectioning command as a heading,
as G4's `main_text` and the AI-use check read it.

## What is compared

- **Funding.** Each entry of each author's `funding` is in the funding statement. An entry
  is found by each of its words that holds a digit, its grant identifier: "ANR-20-CE17-0001",
  "12345". The identifier's runs of letters and digits are found in order, case and dashes
  folded, a separator optional between a letter and a digit and needed between two runs of
  one kind the record writes apart; no digit may stand before or after its digits, nor a
  letter before or after its letters, so "12345" is not found in "123456" and "R01" is
  found in "R01HL123456". An entry with no such word is found by its words in a row, with
  accents, case, marks and `&` folded. A statement that says the work had none ("received
  no funding", "No funding", Elsevier's "did not receive any specific grant", or "None" as
  the whole of a place a funding heading or label opens) while an author's `funding` is not
  empty is `funding-denied`, one finding that lists the record, and no grant is then
  reported apart. Round 1 of #653 narrowed it: "None" under the Acknowledgements says there
  is no one to thank; the funders ("no funding body had any role") and funding of one kind
  ("no external funding", "no financial support from industry", "not funded by any
  commercial entity") deny nothing; and a statement that gives a recorded grant identifier
  is read as giving it, whatever another sentence of it says.
- **Competing interests.** A record declares an interest when it is filled and is not a
  statement of none ("None declared.", the form `init` writes; "No competing interests";
  "Nothing to declare"; "N/A"; Springer Nature's "no relevant financial or non-financial
  interests to disclose"; Elsevier's "no known competing financial interests or personal
  relationships that could have appeared to influence the work"). Each author whose record
  declares one is named in the statement, by family name or by the initials `submit` prints
  ("AE reports ...", as The Lancet writes it), read as written, in capitals, so Ian Smith's
  "IS" is never the word "is". A collective none needs "competing", "conflicting" or
  "conflict", or Springer Nature's or Elsevier's sentence: "no financial interest in the
  device" is none of them. A statement that says none for everyone,
  "None declared." as the whole of it or a sentence such as "The authors declare no
  competing interests", stands only while every record says none: otherwise it is
  `interests-none-contradicted`. "The other authors" and "All other authors declare no
  competing interests" say it of some of them, and are not read so. An
  empty field while another author's is filled is `interests-unfilled`: an empty field is
  not a declaration of none, as `submit` already says.
- **Ethics.** Where `roles.ethics_lead` gives `approval`, the reference is found as a
  funding entry is, in an Ethics section, a Declarations section or the Methods, of the main
  text or the supplement. A sentence anywhere in either that says no approval was needed
  ("no ethical approval was required", "exempt from ethical review") is
  `ethics-approval-denied`, since a paper says it where it says it: the example says it in
  its Data availability.
- **Author contributions.** Where the manuscript has such a statement, each author with
  recorded roles is named in it, by family name or by the initials `submit` prints, as
  written in capitals ("A.E.", "AE", "A. E.", "A E" or "A-E"), and each role recorded is in it in CRediT's words, folded: "Writing – original
  draft" with any dash, "&" or "and", "-isation" for "-ization". Which author holds which
  role is not read. With no such statement nothing is said: many journals collect CRediT
  on the submission form.

## The findings

| Code | When | Severity |
|---|---|---|
| `funding-grant-missing` | an entry of an author's `funding` is not in the funding statement | warning; a failure at submission |
| `funding-denied` | the funding statement says there was none, and an author's `funding` is not empty | the same |
| `funding-not-stated` | an author's `funding` is not empty, and the manuscript has no funding statement | note |
| `interests-author-missing` | an author whose record declares an interest is not named in the statement | warning; a failure at submission |
| `interests-none-contradicted` | the statement says no author has an interest, and a record declares one | the same |
| `interests-unfilled` | an author's `competing_interests` is empty, and another's is filled | the same |
| `interests-not-stated` | a record declares an interest, and the manuscript has no statement | note |
| `ethics-approval-missing` | the approval reference is not in an Ethics section, the Declarations or the Methods | warning; a failure at submission |
| `ethics-approval-denied` | the manuscript says no approval was needed, and the record gives one | the same |
| `credit-author-missing` | an author with recorded roles is not named in the contributions statement | the same |
| `credit-role-missing` | a role recorded is not in the contributions statement | the same |

The two notes: with no statement, the record still has something to declare, and a journal
that asks for the statement has G4's `missing-required-statement` already, while one that
collects it on its form has the declarations `submit` writes. A note says it without
failing either. Each hint says what to write, and that authors.yaml is the record, or that
the record is what is wrong. With no authors.yaml, or none of these fields filled, nothing
is said. A paper in no project has no authors.yaml, so `audit` does not run the check.

## Tests

The reading of statements reads text, so it is held over generated inputs:
`tests/generated.py` draws papers whose declarations give a grant identifier, a funder in
words, an author with an interest beside one with none, an approval reference and CRediT
roles, each written in a typography drawn (dashes, case, accents, line breaks, emphasis,
initials, the author with an interest by name or by initials, the contributions by author
or role first), under headings drawn,
numbered or not, and labels drawn, opening a paragraph or alone in one, with every near
miss in each example: an
identifier with a digit more, a funder with a word changed, a family name changed, the
initials written as a word in lower case, a role left out, a collective none, a denial of
funding. `tests/readings.py` gains the reading and
`tests/test_properties.py` the property, with broken rules in `BROKEN` that it must catch
under a dozen seeds. Each finding has its case in `tests/test_corruption.py`, the LaTeX twin
and the supplement among them.
