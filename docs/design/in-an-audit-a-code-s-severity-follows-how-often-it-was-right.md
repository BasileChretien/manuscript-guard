# In an audit, a code's severity follows how often it was right

`check` reads a project whose names, results and dictionary are its own, and its severities
are the gates' and the stage's. `audit` and `compare` read papers written without the tool,
where a code can be wrong more often than right. Their findings are judged on the corpus of
real papers (`docs/corpus.md`), and from the judged findings a code's severity in the reports
where it was measured is set by one rule (the author's decisions of 2026-11-20).

- A code becomes INFO there when at least 10 of its warnings and failures are judged, under
  half of them are true, and the false ones come from at least 3 papers. False alarms in one
  or two papers, or fewer than 10 judged, leave the severity alone: those go to a fix of the
  rule.
- A code lowered goes back up once a fix measures 0.75 or more.
- A code at INFO with at least 10 judged and 0.9 or more true becomes a warning, except a
  code that says what the project lacks (`no-results`, `no-review`, `no-journal-chosen`).

The table is `auditing/measured.py`, applied where the two reports take G6's and G14's
findings (`auditing.gates.run_gates`, which both run), where the audit says what it read of
a PDF's reference list and which numbers of the Abstract it found nowhere the paper reports,
and where `compare` says a sentence's claim changed; `check` never reads it. Measured on main
at d056f71, the next two rows at 0949b4b, once the two judges had read the findings no
verdict covered (`docs/corpus.md`, "Judging"), the last at 77abd45db and again at f1bd2fad5,
and `model-artefact`'s again at 27b5cfb:

| Code | Read from | Judged | True | False ones from | In `audit` and `compare` | In `check` |
|---|---|---|---|---|---|---|
| `code-name-in-prose` (G14) | any format | 50 | 18 | 8 papers | INFO | warns, fails at submission |
| `model-artefact` (G6), every rule | any format | 30 | 1 | 11 papers | INFO | fails from drafting |
| `entries-not-told-apart` (G7) | any format | 13 | 13 | none | warning | not given |
| `abstract-not-found` (audit) | any format | 21 | 8 | 5 papers | INFO | not given (G4's of that name warns) |
| `claim-negation` (compare) | any format | 17 | 1 | 4 papers | INFO, in `compare` (`audit` gives none) | not given |
| `abbreviation-used-before-defined` (G14) | PDF only | 85 | 49 | 16 papers | INFO from a PDF; a warning from Word, LaTeX or Markdown | warns |

An entry can hold for one format, and the last row is the first that does (Basile,
2026-11-23, "INFO on PDFs now"). G14 reads a PDF's text with its paragraphs gone, so a table's
or a legend's words look like prose and a short form in one looks used before its definition.
Its figures count every reported finding read from a PDF, by the verdicts as the ledger
leaves them: the `audit` of a paper that is a PDF (25 true of 65, the false ones from 12
papers) and the `audit-pdf` of a LaTeX paper (10 of 16, from 5), together 35 of 81 (0.432).
The corpus holds no Word paper's own PDF, so none is in the count. On text not read from a
PDF the code was right 111 times of 166 (0.669). What
decides is what a finding was read from, which is the file audited: a LaTeX or Word paper's
own PDF, audited as a PDF, is text read from a PDF, and its source keeps the warning.
Rebuilding a PDF's paragraphs is another piece of work, and the code stays a note there until
a fix measures 0.75. #802 rebuilt them for G6 and G14, and the row is that fix's measure, at
f1bd2fad5: 49 true of the 85 judged findings present on text read from a PDF (0.576), the
false ones from 16 papers. Short of 0.75, the code stays a note there (Basile, 2026-11-26,
"Keep INFO, the 0.75 rule").

The Abstract's numbers found nowhere were false where the paper gives the number another
way: written out as a word, as a proportion where the Abstract gives a share, inside a name
(a source's designation, an arXiv identifier). Each is a fix of its own, and the code stays a
note until one measures 0.75. G4's `abstract-not-found`, a journal's Abstract missing, which
`check` and an audit with `--journal` give, is another finding under the same name, and keeps
its warning: an entry of the table names the gate it was judged under. A sentence that may
now say the opposite was false mostly where a section was rewritten, its new negations those
of new sentences rather than a claim reversed; `reworded`, which reads one edit of a
project's own text, keeps the warning.

`model-artefact` holds for every finding of the code, each rule of the `artefacts` section
of `data/ai_writing.yaml` (Basile, 2026-11-25, "INFO in audit"). At d056f71 the row held for the bare placeholders alone, `placeholder-slot`
("[url]", "[citation needed]") and `placeholder-word` ("xxxx", "TBD"), 1 true of 12; a slot
that tells the writer what to put, an instruction left for the writer, a journal template's
instruction to its authors and a model's markup or voice kept failing in both reports, since
such words were taken to have no innocent reading (Basile, 2026-10-21). On the corpus at
27b5cfb they had one: of the code's 30 judged findings in the reports the table is applied
to (an audit, of a paper or of its own PDF, and `compare`), 1 was true, and the two still loud
were a template's "Sample table title" and a "todo", both false (a chat assistant's register,
the other kind that failed, had gone with #779). Unfilled placeholder text was right 1 time
in 25, a chat assistant's register 0 in 4 and a template's instruction 0 in 1; `check`'s own
13 judged were false too. So every finding of the code is a note in `audit` and
`compare`, and `check` fails them from drafting as before, where a leftover is the author's
own.
`identifier-malformed` (13 true of 14) and `reference-field-missing` (41 of 41) were measured
in `check`, where they wait for internal review; the audit gives neither, so neither is in
the table. `check` keeps them waiting: they are right, but a reference list is still changing
while a paper is drafted (Basile, 2026-11-20).
