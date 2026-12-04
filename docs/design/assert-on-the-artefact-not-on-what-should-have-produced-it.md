# Assert on the artefact, not on what should have produced it

Two defects shipped in the annotated copy because the tests checked an intermediate. The
highlight never reached the page — the test asserted that the character styles existed in
`styles.xml`, which stayed true while OOXML discarded them, since a run carries one
`w:rStyle` and pandoc's Link writer had already taken it. And the copy contained no tables,
because only *value* bindings were substituted. Neither failed anything; both were found by
opening the document.

`tests/test_artifact.py` unzips what was built and asserts what a reader would see: the
highlights are present and coloured, the tables and the figure are there, no placeholder
survived to the page, the source digest and the paragraph identifiers travel inside the
file. Slower than testing the code that was supposed to do it, and the only kind of test
that would have caught either.

And `example/` is checked against the public API, because the example is the spec — every
new user copies it. `code_list()` existed for a day with nothing in `example/` using it: the
one API added to make a reporting requirement satisfiable, absent from the artefact that
demonstrates the toolkit.
