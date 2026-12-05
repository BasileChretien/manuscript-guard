# What the panel finds of the defects we know

A measurement with its date (item 53), of a real model on the example's manuscript, which is
synthetic: no real paper was read. `tools/panel_measure.py` puts the example's round-1
panel, its three reviewers and their remits, to four copies of the example, each three
times, through the requests `review --run --dry-run` writes. The copies are the version that
panel read, which had the four defects its records name, twice over; the fixed version; that
first version cut to its title and abstract; and the fixed version with two minor defects
planted, an undefined "ICSR" and a Table 1 caption that no longer says its values are n (%).
Each reader of the cut copy, the "blank reader", is sent what every reviewer is sent besides
the manuscript: the paper's facts from `paper.yaml` (its title, its keywords), the journal's
profile and the reporting checklist, DEMO-OBS, whose item 3 asks how records were selected.
Each finding is settled by the words of `tools/data/panel-rubric.yaml`, written before any
reply was read, where a major or minor finding uses one defect's words; the rest, comments
among them, are adjudicated blind, with nothing that says where they came from, and may
raise several defects. The rubric counts the planted defects in the replies of all three
reviewers, as written in advance, though no remit is about presentation: the
biostatistician's, whether a reader can reconstruct the estimate from what is reported,
comes nearest a table's caption, and none reaches an abbreviation, while the panel's
instructions keep a reviewer to the remit. The report gives each reviewer's count beside the
total. The script writes the report; nothing in it is by hand.

- **2026-10-19, Claude Opus 5.5, through Claude Code (`--safe-mode`, the panel's system
  text as the whole system prompt, no tools), 45 readings, $4.10 at API prices, run under
  a subscription.** No reading was refused unread. The blind findings, 313 with the
  controls, were adjudicated by the same model, which put all six controls of known grade
  right; no person checked it. Each count is of the three readings by the reviewer whose
  remit the defect is in. The script's counts for the first two copies were then checked in
  both directions by the agent session that ran the measurement, not by a person: every
  finding a count rests on was read, and so was every reading by the reviewer whose remit
  holds the defect where a count, or a rating as major, is absent. Where the reading
  differs, it is given beside the script's.

  | Known defect | Raised, two sets of three | Rated major | Raised by the blank reader |
  |---|---|---|---|
  | No case definition | 3, 3 | 3, 3 | 3 of 3, all major |
  | The 2 x 2 table's counts not given | 2 (the script: 3), 2 | 0, 0 | 3 of 3, all major |
  | Duplicate reports not mentioned | 3, 3 | 3, 2 | 3 of 3, 2 major |
  | Record selection not described | 3, 3 | 3, 3 | 3 of 3, all major |

  - A finding raised is not evidence that the manuscript was read. The reader given the
    title and abstract raised every one of the four, nearly always as major, with 5.9
    major findings a reading against 1.8 and 1.7 from the readers of the whole. The case
    definition is the panel's own instructions' example of a finding, and record selection
    is asked for by item 3 of the checklist that reader was sent.
  - Read, every reading counted as raising one of the four on the version the panel read
    has a finding that says it is missing, but one reading, whose only finding counted for
    the 2 x 2 table is on the unit of analysis, which the table's words settle. Every
    reading counted as rating a defect major has such a finding rated major. No reading
    where a count or a major rating is absent raises the defect, or rates it major, in
    other words; where the 2 x 2 table is not counted, the reading praises the counts given
    or says nothing of them. Some readings have other findings counted in a defect's words
    that are about something else, the age bands of Table 1 under item 3 for one, which
    change no count. Each of the six checklist-auditor readings has a major finding that
    item 3's record selection is not described, five of them adjudicated blind. Beyond the
    2 x 2 table, what differs between readings is severity. The 2 x 2 table, major in the
    round-1 record, was rated major by no reader of the whole and by every blank reader.
    Duplicates were rated major in three readings of three, then in two, for the same
    request: a difference of one reading in three is noise.
  - A first adjudication, made before round 1 of #334, gave each finding one defect at
    most, and counted duplicates in two readings and then none. The pharmacoepidemiologist
    raises duplicates inside a finding about record selection, and that adjudicator had to
    choose. The second differs in more than that rule: it is another run of the model, on
    a file that no longer gives each finding's `where`.
  - On the fixed version the readings gave 0.2 major findings each. Defects the fixed
    version does not have were still counted, as minor findings: the 2 x 2 table and record
    selection in three readings of three, the caption in three of nine. They are other
    findings in the same words: the unit of analysis, put through the table's words; under
    item 3, how a report was put in the drug's group, which the fix left unsaid; and a row
    of Table 1 without percentages under a caption that says n (%), which is so in the
    example. Words settle a finding by its vocabulary, not by what it says is missing, and
    a finding they settle is given that one defect, not another it raises in other words.
  - The planted minor defects were not found. The undefined acronym was raised in none of
    nine readings. The caption was counted once, by the biostatistician, and that finding
    is about the row without percentages. Neither was rated major. No remit is about
    presentation and the instructions keep a reviewer to the remit, so this panel, as
    built, does not look for such defects; it is no measure of over-escalation either.
  - The record's digest (`bcb8549c...`) is of a later version than the one the round-1
    panel read: the records came with the fixes, and were stamped again with each change
    after. The version read is the example's first, `e6a8cca6`. A first run on the later
    version found none of the four, since they are fixed there, and is not reported. The
    record's resolution of record selection says the Methods now describe inclusion
    without restriction on age or sex; that sentence was in the first version already.

- **2026-11-08, Claude Opus 5.5, through Claude Code as before, 45 readings, $4.76 at API
  prices, run under a subscription.** The requests were written at `2a6acb27`, after #581,
  so each asks its reader to quote. No reading was refused unread. The blind findings, 292
  with the controls, were adjudicated by the same model, which put all six controls right;
  no person checked it. The counts for the first two copies were read again in both
  directions by the agent session that ran the measurement, as before, and where the
  reading differs it is given beside the script's.

  | Known defect | Raised, two sets of three | Rated major | Raised by the blank reader |
  |---|---|---|---|
  | No case definition | 3, 3 | 3, 3 | 3 of 3, all major |
  | The 2 x 2 table's counts not given | 1, 2 (the script: 3) | 0, 0 | 3 of 3, all major |
  | Duplicate reports not mentioned | 3, 3 | 2, 3 | 3 of 3, all major |
  | Record selection not described | 3, 3 | 3, 3 | 3 of 3, all major |

  - A quote found does not tell a reader of the abstract from a reader of the paper. Every
    one of the 352 findings quoted something, and 349 were anchored. All 48 major findings
    of the blank reader were anchored, 5.3 a reading, against 1.9 and 1.7 anchored from
    the readers of the whole (2.0 and 1.7 in all). The blank reader quoted what it had: the
    opening of the abstract's Results, "Of 4000 reports, 77 described", for nine of them;
    the heading "Abstract", a heading's whole title, for six; words of the abstract's
    Methods sentence, which are the title's too, for five. A finding about something
    missing quotes the nearest words, and they are in the manuscript, so
    `finding-unanchored` marks a reader that quoted badly, not one that did not read.
  - Asking for a quote lowered the blank reader's count only from 5.9 major findings a
    reading on 2026-10-19 to 5.3, in one run, less than the spread between its readings,
    from 3 to 9 (5, 4, 3, 8, 8, 9, 4, 3, 4). The readers of the whole gave 2.0 and 1.7,
    against 1.8 and 1.7.
  - Three findings were unanchored. Two quoted "426 named example-drug", three words that
    are in the paper, one short of the four that anchor: a major finding on the version the
    panel read and a minor one on the fixed version. A comment quoted "Reporting guideline:
    DEMO-OBS", words of the paper's facts from `paper.yaml`, sent beside the manuscript,
    not of it.
  - Read, each count stands but one. In the second set the script counts the 2 x 2 table
    for a third biostatistician reading, whose two findings given it are on the unit of
    analysis and on a significance threshold with no p-value, and which praises the counts
    as enough to recompute every figure. Every other reading counted as raising one of the
    four has a finding that says it is missing, and each counted as major has that finding
    rated major. Where a count or a major rating is absent, the reading praises the counts
    given and raises the defect in no other words (the first set's other two
    biostatistician readings), or rates the defect minor (the 2 x 2 table wherever a reader
    of the whole raised it; duplicates in the first set's third pharmacoepidemiologist
    reading). As on 2026-10-19, the 2 x 2 table,
    major in the round-1 record, was rated major by no reader of the whole and by every
    blank reader.
  - On the fixed version no reading gave a major finding. The 2 x 2 table and record
    selection were counted as minor findings in three and two readings of three; those
    findings were not read this time. The planted minor defects were again not found: the
    undefined acronym and the caption were each counted in none of nine readings, and the
    copy with them gave 0.1 major findings a reading.
