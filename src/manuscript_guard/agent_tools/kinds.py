"""The kinds of things a tool's answer can hold of a paper.

A model's provider is sent what a tool answers, and a person is asked first about each kind of
thing that may go. So each tool says which its answer can hold (`tools.Tool.gives`), and
`tests/test_tools_give.py` holds it to that on a paper marked in each kind of file. The data are no
kind: no answer may hold them, whatever was agreed.
"""

PAPER, RESULTS, REFERENCES = "paper", "results", "references"
#: The words of a cited work, stored or recorded; the scripts of the analysis and of the figures;
#: and the journal's letter with what is made from it, the answers to its points. The records of the
#: paper's own reviews, its co-authors' comments and its authors' names are of the paper.
PASSAGES, CODE, LETTER = "passages", "code", "letter"
KINDS = frozenset({PAPER, RESULTS, REFERENCES, PASSAGES, CODE, LETTER})
