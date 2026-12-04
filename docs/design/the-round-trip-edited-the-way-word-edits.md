# The round trip, edited the way Word edits

A read-only review built the example, edited `word/document.xml` the way Word does (a move
and a rewording together, a split, a join, a tab, a tracked deletion, a digit added to a
number) and imported each. Every one either damaged the Markdown source or misreported what
happened, and most exited 0. The source of truth was being rewritten by the command whose
whole purpose is to protect it.

The tests had only ever edited text *inside* a paragraph, one edit per document. Every
failure was at a boundary those tests never crossed: between two operations applied to one
file (offsets taken before a reorder, used after it), between paragraphs (a split, a join),
between a regex and the XML it was guessing at (`<w:t[^>]*>` matching `<w:tab/>`), between
a value and the digit next to it (`3.84` found in `13.84`). And one was the recurring defect
in its purest form: DESIGN.md and the module docstring promised a refusal naming the value
and its key, and the test named `..._refused_and_named` checked only the exit code.

Two findings were not in the importer. The broken placeholder it wrote passed `check`,
because the loose pattern needed a closing brace to call anything a placeholder; it now
needs only the namespace-and-key shape. And the document sent to co-authors carried the
builder's home directory twice: the bibliography's path as a document property, and the
figure's as the picture's description. Pandoc now runs from the project root with
relative paths. `tests/test_roundtrip.py` holds each case as a document edited the way Word
would edit it.
