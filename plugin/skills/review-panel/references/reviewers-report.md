# Writing the reviewer's report from a round

Once a round's readings are filed and sealed, the report to the authors, or to the editor, is
drafted from them, and the works the report itself cites are held to what they say.

## 1. The skeleton

```bash
manuscript-guard audit paper.pdf --lookup --json > audit.json    # the person's, if not run yet
manuscript-guard review --report report.md --round <n> --audit audit.json
```

`--report` writes, never over a file:

- a section per remit, each reading's major and then minor findings as its reader wrote them,
  with the reader, the finding's id, its quote and where it stands; the comments are counted;
- "How this review was prepared": each reading's verdict, its counts of major, minor and
  comment findings, and how many of its quotes the seal found; and from the saved audit, the
  numbers read and set aside, what a match is worth by chance, and what the lookup of the
  paper's references found;
- empty Summary and References headings.

`--round` defaults to the last round with a panel; `--audit` is optional, and without it the
report says the audit's figures were not given. The skeleton quotes the paper: each quote is
its words. Keep the file as you keep the paper.

The prose is yours, or the person's: the summary, what brings the readers' findings together,
which of them the report asks for and in what order. Never write that a number was verified:
the toolkit found a quote, matched a number and said what a match is worth; that is all it
did. A finding that two readers raised is one point of the report, said once.

## 2. The report's own references

A report that cites a work says what the work found, and is held to it as an author is. Number
the works under the References heading, each with its DOI or PMID, and cite them as `[3]`. For
each sentence that cites a work, copy the words of the work it rests on into the report's
passages file, which sits beside the report with its name and `.passages.yaml` (`--passages`
names another):

```yaml
schema: manuscript-guard/report-passages/1
passages:
  - sentence: Earlier work found a lower rate at higher doses [3].
    cites: 3
    passage: higher doses were associated with a lower rate
    from: abstract        # or the path of a stored copy, or record with why
```

`from: record` with `why` is the honest entry where only the bibliographic record could be
checked: a paper of 1951 with no abstract, or a formula that is not in its paper's abstract.
The check says so plainly, and fails nothing. Never write a passage from memory, and never
judge one for the person: `support`, `judged_by` and `judged_on` are a person's, by name.

```bash
manuscript-guard review --report-check report.md --lookup --dry-run   # what would be sent
manuscript-guard review --report-check report.md --lookup             # once the person says yes
```

It sends only the report's own works: each entry's DOI and PMID, an entry with neither by its
title, first author and year, and each work's PMID or DOI to Europe PMC for its abstract. No
sentence of the report, and nothing of the reviewed paper. Show the person the dry run and run
it only when they have said yes, as for `audit --lookup`.

It exits 1 on a citation with no entry, a citation it cannot hold to the list (by author and
year), a cited work not looked up (no `--lookup`, a dry run, or no registry knows it), a work
retracted or withdrawn, a citing sentence with no passage, and a passage not where `from` says
or not checkable there. A sentence that claims more than its passage, "showed" for a work that
found an association, is a warning that names the words that moved: read it, and say what the
work says.

Quote the paper on lines that open on `>`, with a blank line above, as the skeleton does: a
quoted line is the paper's, and the numbers in brackets in it are not held to the report's
References. A `>` straight under a line of the report's own is that paragraph's, as pandoc
reads it, so rewrap a sentence that would put one at a line's start.

## A paper a journal sent to be refereed

No text of it leaves the machine. Its panel is read by local models only (route B with Ollama
models that run here, never a cloud one) or by the person (route A), never by an agent whose
model runs elsewhere; no registry is asked anything built from the paper; and the person runs
the audit. In a folder marked by `confidential-paper.yaml` no panel runs at all: open, list and
search nothing there. The skeleton quotes the paper, so it is the person's to read, not yours. The report's own
lookups are not built from the paper, and may be run once the person has read the dry run.
