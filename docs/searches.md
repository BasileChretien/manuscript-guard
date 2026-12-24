# The searches a paper rests on

A review rests on its searches, and a reader can only judge one they could run again. So the
searches are kept in the project: what was asked, where and by whom, and what each run brought.
Any paper may keep them. One that keeps none is asked for nothing.

You run each search yourself, on the database's own site. `manuscript-guard` cannot run one yet.

## Write the search down

`literature/searches.yaml` is yours to write:

```yaml
schema: manuscript-guard/searches/1
searches:
  - id: embase                # never changes: lowercase letters, digits and underscores
    source: Embase
    platform: Ovid            # where several give access to it
    kind: database            # or register, website, organisation, citation, contact
    strategy: |
      1. exp lithium/
      2. (kidney adj2 injur*).ti,ab.
      3. 1 and 2
    limits:
      languages: [en, fr]
      why: the team reads these two
    written_by: Ada Example
    checked_by: Ben Example
```

The strategy is copied from the database exactly as it ran, and not typed again. A search with
no words of its own is described: the works cited by the reviews found, for a `citation` search.
`years` and `other` are further limits.

## File what it brought

Save the records from the database, then:

```bash
manuscript-guard record search --search embase --records 640 --on 2026-11-02 --as "Ada Example" --file part-1.ris --file part-2.ris
```

`--records` is the number the database showed on its page of results. `--file` is given once for
each file it gave. Three formats are read:

- **RIS**, as Embase, Scopus, Web of Science, the Cochrane Library, Ovid, EBSCO and ProQuest
  save it, and as a reference manager does;
- **PubMed's own**, which PubMed calls "PubMed" under Save;
- **CSV**, with a heading for the title: PubMed's, Scopus's, a trial register's, or one you
  typed for a website. It is saved as UTF-8. A workbook is not read. In one you type, a source's
  own number for a record goes under `accession number`: many files keep the issue's in `number`.

The run is filed in your name, as your word for what you searched and what the page showed. So
where an agent is about to run the command for you, the plugin's hook asks you first, or refuses
it where the agent's tool cannot ask, as Codex cannot: you then run the command yourself.

The command writes three things and changes none of them later:

| File | What it holds |
|---|---|
| `literature/searches/embase-1.yaml` | the run: the strategy as it was that day, who ran it, both counts, and a digest of each file |
| `literature/searches/embase-1.csv` | a row for each record: the source's number, DOI, PMID, title, authors, year, journal, volume and first page |
| `literature/searches/exports/` | the files as they came. They hold abstracts, which belong to the publishers, so git leaves this folder out |

The same search run again, for an update, is `embase-2`, and the first run stays.

**The two counts have to agree.** A database limits how many records one export may hold, and it
is easy to save the first 500 of 640. So a run whose files hold more records or fewer than the
database showed is refused. Where the files are whole and the numbers differ all the same, say
why with `--why`: some databases leave duplicates out as they export.

A run that found nothing needs no file. For a website that exports nothing, give `--why`, or
type what you found into a CSV.

A run recorded wrongly is taken away, its `.yaml` and its `.csv`, and recorded again. It is never
edited.

## What `check` says

| Finding | When |
|---|---|
| `search-record-edited` | a run or its rows are not as they were filed, or one of the two is gone. It fails from drafting |
| `search-count-mismatch` | the counts differ and nobody says why, in a run that was not filed by the command. A warning from drafting, a failure at submission |
| `topic-not-searched` | a topic of `literature/topics.yaml` that no search names: a warning from drafting, and in a review a failure at submission. Any other paper may cover a topic from what its authors know, and is not stopped |

The last needs a [list of topics](design/a-topic-the-paper-means-to-cover-ends-in-it-or-in-a.md).
A search for every cause of an injury finds a medicine it does not name. Give such a topic the
search's id, and say the same way which search found nothing:

```yaml
    searches: [embase]        # meant to find this topic without naming it
    nothing_found:
      searches: [embase]      # or a query written out
```

A topic is held to the strategy as it ran. Words added to the list since then count once the
search is run again and filed.

A topic of several words is also named by words a strategy asks for near each other: `kidney adj2
injur*` names the topic "kidney injury", and so does `NEAR/2`, `N2`, `W/2`, `PRE/2` or `NEXT` in its
place. Only the plain form is read. On each side of the operator stand the topic's words and no
others, or one group of alternatives joined by OR: `(kidney or renal) adj2 (injur* or failure)`.
Any other form names no topic of several words, though the search may look for it:

| Not read as "kidney injury" | Why |
| --- | --- |
| `kidney AND injury` | the words may stand far apart |
| `acute kidney adj2 injur*` | a further word on one side |
| `(acute or chronic) kidney adj2 injur*` | a word beside the group |
| `(kidney or (renal or nephr*)) adj2 injur*` | a group within a group |
| `kidney adj2 (injur* not stone*)` | AND or NOT within a group |
| `acute adj2 kidney adj2 injur*` | a second operator |
| `"injury kidney"[tiab:~2]` | PubMed's own way of asking |

Give that topic the search's id. For `acute kidney adj2 injur*` you can also add "acute kidney
injury" to the topic's `terms`, which that query does name. A word cut short is read by itself, in
these forms too, as `lith*` is for lithium: `kidney*` names the topic wherever it stands.

A search on the list that has not been run is not reported, and neither is a strategy that is a
poor one: ask a librarian to read it, and name them in `checked_by`. The other limits are under
[Known gaps](design/known-gaps.md).
