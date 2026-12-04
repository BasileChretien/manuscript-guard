# The data dictionary is one contract with three readers

A plan that sets out an analysis of data that do not exist yet (a survey, a chart review, a
cohort, a trial, an extraction form) has a second thing to settle before the data do:
exactly what will be collected. `design/data_dictionary.yaml` says it, one entry for each
variable: its name as the data will hold it, its label, a definition precise enough that
two people recording it from the same source record the same value, its type, its unit, its
codes or its range, the codes that mean missing, whether it is required and where it
applies, the form and the visit it belongs to, who records it and from what, the variables
it is derived from and how, the validated instrument and item it records, the standard
definition it follows (MedDRA, CTCAE, ICD-10), the reporting-checklist items that need it,
and, where nothing in the plan needs it, the reason it is collected. The same file describes
data that already exist: a dataset in several tables names them (`datasets`), and a name may
hold capitals or dots, since an existing dataset's columns do.

Three readers take it as it is written. G12 holds it to the plan. The data-quality checks
hold the collected data to it: its `study_period`, `pattern`, `within_study_period` and
`rules` (an order between dates, a set of variables unique per row, or a rule the author's
script tests) are for them, and were agreed with that work so that the schema changes once.
And the export gives it to whoever builds the form. One loader serves all three,
`contracts/dictionary.py`, and what it accepts is what all three trust.

**A dictionary that does not read fails, at every stage.** G12 warns and never blocks, but
a malformed contract is not a plan with a gap in it: a data check that read a variable's
codes from the wrong list, or an export that wrote them, would be worse than none. The
schema says the shape; the loader says what a schema cannot, each as `dictionary-invalid`
at its line: a name or an id given twice, a reference to a form, a list of codes, an
instrument, a dataset or a variable that is not there, codes on a type that has none, a
binary variable without two, a code given twice or as both a value and a missing code, a
range on a type that has none or a bound its type cannot read, a pattern that does not
compile, a condition on a variable with no codes. It is said once, by G12; the other readers
are handed nothing and say nothing of the file's shape. A gap in the plan is not a fault of
the file: a categorical variable whose codes are not decided yet, or a derived variable whose
inputs are not in the dictionary, reads, and is G12's to warn of. A project with no
dictionary is not asked for one.

**A value is compared as text, so YAML may not read it first.** `1` and `"1"` are one code.
PyYAML reads some plain values as something else before any check sees them: `010` as the
number 8, `8:30` as 510, `1_000` as 1000, an unquoted `No` or `off` as false. A code `010`
read as 8 would never match the data's "010", and `label: No` would fail the schema with
"False is not of type 'string'". Each is refused at its line with the words to write
instead, in quotes, and the schema's own finding on that line is left out as the same
fault said less usefully. Where the value is a yes or a no, `required: yes`, the word means
what it says and is read (round 1 of #382). A code written `1.0` or `+1` is refused too:
JSON Schema takes the first for an integer, and as text the two are "1.0" and "1". A number
written as it reads, `200.0` or `-0.5`, is left alone. And a key given twice in one mapping
is refused at the second: YAML keeps the last without a word, so a code list given twice
under one name handed its second codes to every variable that named it (round 1 of #382).
A variable that gives both `values` and a `code_list` is refused for the same reason.

**The dictionary is held to the plan, both ways.** Every variable the analysis uses is to be
collected, with its definition, and nothing collected that nothing needs (Basile,
2026-10-20). So G12 reads the plan for the variables it names, and the plan names one by
writing it in backticks exactly as the dictionary names it, `age`, anywhere outside its
Deviations section and the sections under it (Basile chose this of three ways, 2026-10-21:
names read from the Planned results alone would have left a covariate named only in the
Analysis unchecked, and a list of uses kept in each entry would have been the same fact in
two files). A code span that is a dictionary name is a use of it, a dotted one included. A
span that reads as a variable's name, letters, digits and underscores from a letter, and
that the dictionary lacks is `plan-variable-undefined`, at its first mention; where the
dictionary has the name in another case, the hint says so. Code is written so that it does
not read as a name, `glm()` or `stats::glm`; a result's key has a dot; nine values, `NA`, `NULL`,
`TRUE`, `FALSE`, `None`, `True`, `False`, `NaN` and `Inf`, are not read; nor is what
masking hides, a fence or a comment. A heading that names both the planned results and a
change is the Deviations where the change comes first, as the list is read. The plan's
title is not its Deviations: "Statistical analysis plan (amendment 2)" heads the plan
(round 1). The title is a first heading at level 1 with a deeper one after it, whatever
follows, so an appendix at its level leaves it a title; a first heading at level 2 is a
section, so a plan with no title that opens with "## Amendment history" is not read there
(round 2; Basile chose the level, 2026-10-21). In the other direction, an entry is needed
where the plan names it, where
a variable the plan needs is derived from it or asked under it (`applies_if`), again and
again, where it names a reporting-checklist item, or where it gives a reason, and so are the
inputs and the condition of an entry kept for an item or a reason (round 1); any other is
`dictionary-entry-unused`. A reporting item is looked for in the guideline's checklist where
the project holds one (`dictionary-reporting-item-unknown`), and is a note where it does
not. Whatever the plan, an entry that leaves its codes undecided, a derivation without its
inputs or inputs without it, an input the dictionary lacks, or a derivation that ends in
itself, is said. All of these warn at every stage, as the rest of G12 does (Basile,
2026-10-21); without a plan only the last group is asked. The `data-dictionary` skill
drafts the dictionary with the author from the plan, and names a validated instrument and
its licence rather than writing its items. The reading is held over generated plans
(`plan variables` in `tests/readings.py`), one section of every kind in each.

**The dictionary is written out for whoever builds the form, and is not changed by it.**
`manuscript-guard dictionary` writes three copies of it, each a function of the file alone
and written again whenever it changes (Basile asked for the export with the rest,
2026-10-21). `--redcap` is REDCap's data dictionary, the CSV its Online Designer imports:
the eighteen columns of its template in its order (as REDCap writes them in a dictionary it
downloads, and as REDCapR and ReproNim's reproschema-py read them, read 2026-10-21), each
variable on the instrument its `form` names, a coded one as a radio field with its codes
and its missing codes as choices (`1, Male | 2, Female`), the others as text fields with
REDCap's validation for their type (`number`, `integer`, `date_ymd`, `datetime_ymd`,
`time`) and their range as its minimum and maximum, `applies_if` as branching logic, the
definition as the field annotation and the unit as the field note. REDCap takes the first
field for each record's identifier, so the first `identifier` variable comes first, and
its form first. A derived variable is left out and said: the analysis computes it, and
REDCap's calculated fields are a language of their own. A name REDCap cannot take, one
with a capital or a dot, is refused rather than changed, since a renamed field would no
longer be the variable the plan and the data checks name; so is a dictionary with no
identifier or with a coded variable whose codes are not decided, and nothing is written.
`--csv` is one row per variable and one column per key of an entry, for any other system;
`--outline` is the form in Markdown, form by form, each question with its responses, its
skip and whether it is required, a validated instrument's items marked as the licensed
instrument's wording, and what is derived and not asked.
