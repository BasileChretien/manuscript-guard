# The questions only the authors can answer

Found on a real study (issue #803; 25 and 26 November 2026): an agent drafted a whole
manuscript without asking who the authors were in which order, their CRediT roles, their
funding and interests, or the ethics approval. It wrote placeholders, and `check` passed at
drafting. The project-setup skill names these questions, and nothing in the tool made them
come first. Basile's answers (question boxes, 2026-11-26 and 2026-11-30): an answer stays in
the field that uses it, and a question is open while that field is absent, empty or a
placeholder; a note at design and analysis, a warning from drafting, a failure from internal
review; and an author with no funding says so, `funding: ["None"]`, since an empty list is
what a file never filled holds.

- **The table** is `data/author_questions.yaml`: seven questions, each with its `id`, the
  words it is asked in, why, and where its answer goes. Five are read in authors.yaml
  (`author_questions.open_in_record`): the authors with their affiliations, the corresponding
  author with an e-mail address, and, for each author, `credit`, `funding` and
  `competing_interests`. Those of each author wait for the byline: until every author has a
  name and an affiliation that is not the one `init` writes, the one question is who they are.
- **Two are answered in the manuscript**: where the data and the code are, and which ethics
  approval, or why none. G4 already says their statements missing, on the same ladder
  (`declaration-missing`), so this check says neither again, and `next` takes G4's finding as
  the question. Where all the manuscript has is a heading over nothing, a comment or a
  placeholder, G6's among them, G4 says the heading or the placeholder and not the statement,
  and this check asks (round 1 of #902: the headings an agent writes silenced both questions).
  An approval under `roles: ethics_lead` is an answer: the statement is then only to be
  written; and one marked as to come is asked whatever the manuscript says, beside
  `declaration-missing` where it says nothing.
- **What the issue listed beyond the six kinds is asked elsewhere**: the design, the journal,
  the English, the guideline, the format, the registration and the statistician by `setup
  questions` and by `next`'s own choices, and the AI use by G4's check of it.
- **`check`** says each as `author-question-open` under G4 (`gates/author_questions.py`), on a
  LaTeX manuscript too. The severity is the statements'
  (`statements.severity_at`), and the policy lists the code at internal review.
- **A placeholder** is, strictly, a field that opens with words no answer opens with (to be
  confirmed, placeholder, TBC, TBD, XXX, "to do:", with whatever is said after); that is as a
  whole one of the others (to confirm, to be provided by the authors, to do, pending); that holds a mark in capitals ("CPP: TBD", "Fees from
  Acme (TO CONFIRM)"); or that is a comment, a bracket, dots or a dash alone, or so in each of its
  paragraphs ("Pending", and "[Insert DOI]" under it). Everything else is
  an answer, "None" and the name Todo among them: wider guesses took "fees that have nothing to do
  with this work" and "Pending patent with Acme" for marks (rounds 1 to 4 of #902). What stands
  under a heading or after a label is read by the first, second and fourth, each paragraph of it,
  as G4 reads what a heading or a label holds, and never a mark in a sentence.
- **`funding: ["None"]`** is read by the words the funding statement's own denials are
  (`disclosures.is_no_funding`), so "No specific funding" and "This work received no funding" are
  too. Such an entry is no
  grant: G4 does not look for it in the statement and does not read a statement of none as
  denying it, and `submit`'s declarations say the paper had none only where every author says
  so (an empty list is still "No funding is recorded.", and the pack says after it how to
  record none). `funding: none`, a word and not a list, in any case, says the same
  (Drug_Japan D23, Basile, 2026-12-10); any other word where a list is expected is refused,
  as before.
- **`next`** puts them first as one action, `ask-authors` (tier 1), with each question in its
  exact words (`asked`), for an agent's question tool; the session's line counts and names
  them; and AGENTS.md and the skills say to ask them in those words and never to fill one from
  a guess or from the authors' other papers. The action is the author's (`who: author`): an
  agent asks and writes the answer down, and does not give it.
