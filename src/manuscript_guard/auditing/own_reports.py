"""Whether a file is a report of a paper this tool wrote: `audit`'s or `compare`'s, written or
printed and saved by a person, or the one `review --report` starts from a panel's findings.

Such a report repeats the paper's numbers, so read as one of the paper's outputs it backs each
of them: 45 in the paper and 46 in the results was found in the first audit's own report, and
the second passed. It is told by what it says of itself, a whole line of its own words or the
keys of its JSON, and never by its name or its numbers. Each is known as every release has
written it: one that is reworded gets a second pattern here, and the first stays, for the files
kept. `audit --package` with no paper says nothing of one, and is not looked for.
"""

from __future__ import annotations

import json
import re

#: The command, words the line holds, looked for first, and the line. PowerShell writes what a
#: command says on stderr into the same file (`> report.txt 2>&1`), so it may be any line; and
#: it may turn the editor's "·" into other signs. An audit counted "numeric tokens" to 0.2.486.
_LINES = tuple((command, words, re.compile(line, re.MULTILINE)) for command, words, line in (
    ("audit", "Audited ",
     r"^Audited \d+ file\(s\)(?: against \d+ distinct numbers from \d+ output file\(s\)\.|\. No "
     r"outputs given: no number was compared with the analysis\.)[ \t]*\n"
     r"\d+ (?:numbers read: \d+ set aside as|numeric tokens: \d+) conventions"),
    ("audit --editor", "Editor's report",
     r"^Editor's report(?: on [^\n]+)?\n {2}\d+ to look at before you decide[^\d\n]+\d+ to ask "
     r"the authors[^\d\n]+\d+ for copyediting[ \t]*$"),
    ("audit --cited", "written by manuscript-guard audit --cited.",
     r"^Cited sentences of [^\n]+, written by manuscript-guard audit --cited\.[ \t]*$"),
    ("--report-draft", "Draft from manuscript-guard ",
     r"^Draft from manuscript-guard \S+: findings and their places only; the judgement is "
     r"yours\.[ \t]*$"),
    ("review --report", ": the panel's findings as its readers wrote them",
     r"^Draft from manuscript-guard \S+: the panel's findings as its readers wrote them, and how "
     r"the review was prepared, from the records; the summary, the prose that brings the findings "
     r"together and the references are yours\.[ \t]*$"),
    ("audit --letter", "[Draft from manuscript-guard ",
     r"^\[Draft from manuscript-guard \S+: read it, change what you need, and delete this line "
     r"before sending\.\][ \t]*$"),
    ("compare", " (v1) with ",
     r"^Compared [^\n]+ \(v1\) with [^\n]+ \(v2\)\. Each line is a fact with its place; none "
     r"says whether a change answers a comment\.[ \t]*$"),
))  # fmt: skip
#: The keys the first release gave each command's JSON, and its `counts`: later ones add to them.
_KEYS = (
    ("audit", {"ok", "compared", "counts", "what_a_match_is_worth", "findings"},
     {"files", "outputs", "numbers", "classified", "matched", "not_found"}),
    ("compare", {"ok", "old", "new", "letter", "comments", "counts", "findings"},
     {"facts_changed", "facts_gone", "facts_new", "claims_moved", "v2_findings"}),
)  # fmt: skip
_OBJECT = re.compile(r"^\{", re.MULTILINE)


def written_by(text: str) -> str:
    """The command whose report `text` is, or "" for any other text."""
    for command, words, line in _LINES:
        if words in text and line.search(text):
            return command
    if '"what_a_match_is_worth"' not in text and '"facts_changed"' not in text:
        return ""
    decoder, end = json.JSONDecoder(), 0
    while opens := _OBJECT.search(text, end):
        try:
            held, end = decoder.raw_decode(text, opens.start())
        except (ValueError, RecursionError):  # no JSON, or nested past what Python reads
            end = opens.end()
            continue
        for command, keys, counted in _KEYS:
            counts = held.get("counts")
            if keys <= held.keys() and isinstance(counts, dict) and counted <= counts.keys():
                return command
    return ""
