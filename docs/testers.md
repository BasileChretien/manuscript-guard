# Testers wanted

**English** · [日本語](testers.ja.md) · [中文](testers.zh.md)

manuscript-guard reads a scientific manuscript and says which of its numbers, words and
references do not hold together. It is alpha. Its warnings have been judged on a set of real
papers ([how often a warning is wrong](false-alarms.md)), and that set holds no results files,
so it says nothing of the comparison of a paper's numbers with its results. That part has met
few real papers.

If you have a paper of your own, one run on it would help.

## What to do

Allow about fifteen minutes.

1. **Audit your paper.** In a browser, with nothing installed:
   [the audit page](https://basilechretien.github.io/manuscript-guard/audit/). The paper is
   read there and is not uploaded. Put your results files under "More options": JSON, CSV,
   TSV, YAML or text. The paper can be Word, PDF, Markdown or a LaTeX project as a .zip.
   At a terminal with [uv](https://docs.astral.sh/uv/), where a LaTeX paper is its .tex file:

   ```bash
   uvx manuscript-guard audit paper.docx --against results/
   ```

   There a PDF needs `pdftotext` ([install](install.md)), and the checks of the writing in a
   .docx need [pandoc](https://pandoc.org/installing.html). The page has both.
2. **Choose one finding that is wrong**, or one fault in the paper that the report missed. A
   missed fault is worth more.
3. **[Report it](https://github.com/BasileChretien/manuscript-guard/issues/new?template=gate-got-it-wrong.md)**
   with the shortest text that shows it and the version you ran. If it is a convention of your
   field, say which field. No patch is needed.

## Your paper stays yours

Issues are public. Post no manuscript, no participant's data, and nothing from a paper you
hold in confidence, such as one you are reviewing. From your own paper, change the words and
the numbers of a sentence and check that the fault is still there: the report is as good.
`uvx manuscript-guard report-issue --about audit --flagged --snippet "…"` runs a snippet alone
and says what it gives ([when the tool fails](failures.md)).

## Who can help most

- Someone with a paper close to submission and its results in files.
- Someone whose field has few papers in [the set the rules were tuned
  on](false-alarms.md#the-papers), such as chemistry, computer science, nursing or agriculture.
- A co-author who edits in Word, in a project that uses `import`. The edits it has been tried
  on were made by script.
- Someone who has never used it, and says where they stopped.

## What to expect

It changes from week to week, and a finding can be gone in the next release, so say which
version you ran. One person maintains it, and no date is promised for an answer or a fix.
