# Every cited work is gathered, or its absence is signed

A co-author's checker page asks whether each cited work says what the sentence citing it says,
and shows the cited page of the work's stored copy. Before this, a work with no copy went out
on the pages with a line saying so: `check` said nothing at any stage, `checker build` wrote
the pages and listed the works at the end, and `next` offered storing them as an optional
step. A co-author was then asked about works nobody could show them.

Basile, 2026-12-11: every cited work's document is gathered before the pages go out, by
`sync-sources` where it can be and by the author's hand where not, and a work whose document
cannot be had gets an exception saying so. Nothing is left silently missing.

## The exception file

`literature/exceptions.yaml` (schema `manuscript-guard/exceptions/1`) is the author's own
file. No command writes it, and the write hook puts to the author an edit that names a signer.
An entry gives:

- `key`: the cited work;
- `reason`, from a fixed list (`paywalled`, `print-only`, `gone`, `restricted`,
  `personal-communication`, `other`), and a `note` in the author's own words;
- `instead`, what stands in on the co-author's page: `abstract` (its stored abstract),
  `secondary` (with `secondary: <key>`, a work that reports it, whose full copy is stored, and
  an optional `passage` that outlines where), `excerpt` (with `file:`, the author's own copy of
  the cited words, typed or scanned, under `literature/`), or `nothing`;
- `by`, the person who says the document cannot be had, and `signed_on`. An agent may draft
  the entry and name itself in `entered_by`; a model's name in `by` is refused, as in
  `attested.yaml`.

It is kept apart from `attested.yaml`, which holds a value read from a source no file can
hold: a work cited for what it says carries no value. `sources.yaml` stays the record of what
`sync-sources` wrote, and now also holds, under `wanted`, what it tried for each work it found
no full text for and the day it first tried that. The page shows that beside the exception.

## What counts

A cited work counts as gathered where `checking/produce.holdings` finds its full text: under
the work's filed name, a file a ledger entry names, or one the record lists, on this computer
or recorded and kept out of git (a fresh clone). An abstract alone is a part of the work, and
needs an exception that says the abstract stands in. A `@software` or `@dataset` entry needs
neither a copy nor an exception, nor does the toolkit's own entry, which the build adds.

An exception counts only where a person signs it and what it says stands in is there. One that
does not count is no exception, so its work is reported once, under the exception's finding.
An author's excerpt that git ignores and this computer lacks counts, as a stored copy does,
where the project keeps its copies out of git.

## What is said

G7 (`gates/gathered.py`) reports a work with neither (`source-not-gathered`, one finding
listing them), an unsigned exception (`source-exception-unsigned`, the author's to sign) and
an exception whose stand-in is missing (`source-exception-stand-in-missing`). Each is a note
while drafting, a warning at internal review, when the pages go out, and a failure at
submission. An exception for a work now stored in full is a note, and one for a work the
manuscript does not cite a warning.

`checker build` writes no page while a work the pages ask about has neither, and names each
with its DOI link. `build` and `set stage` still finish, and say why no page was written. A
page shows each exception in full beside the work: why, who says so and when, who wrote it
down, what stands in, the stand-in's text where it is text, and what `sync-sources` tried.
A secondary work's page, or the author's excerpt where it is a PDF, is drawn as a stored work's
page is. The exception is outside the item's digest, so writing it or rewording it asks no
co-author again.

`sync-sources` looks again for a work with an exception at every run, since one may be had
later, and lists those apart from the works still to be gathered. A copy it then stores is
shown on the page, and `check` says the exception can go.
