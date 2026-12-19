# The README's films: the spec

Storyline A of `STORYLINES.md`, "One question, all the way", chosen by the author on
2026-12-19, with a music bed (CC0). Three films share this look: `idea` (the hero), `audit` and
`coauthor`.

## The hero film, `idea.html` (120.6 s)

The author asked on 2026-12-19 for a longer hero: what the author brings with each decision,
that everything can be changed, and what manuscript-guard brings at every step. It runs in ten
chapters, each with a dock at the foot of three cells: "You decide" (in the person's hand),
"Your agent" and "manuscript-guard". Each manuscript-guard line names, in `data-feature`, the
entries of `docs/features.yaml` that promise it, and `tests/test_videos.py` holds each to an
entry that works.

```text
GOAL:    a researcher who does not program sees what they decide, what the agent does, what
         code checks, and that every decision stays theirs to change.
OUTPUT:  HyperFrames 0.10.50, 1920 x 1080, 30 fps, H.264 MP4 for the README's player.
TIME:    120.6 s. The music bed's bar is 2.425 s; its drums enter at 19.405 s, its break runs
         from 58.2 s and its beat returns at 77.6 s, where the CHECK chapter floods teal.
LOOK:    as before: paper #f6f4ee, pages #fffdf8, ink #1d2840, teal #175f63 for what is checked
         and the agent, red #c9502f for the one caught mistake, brass #e6c878 for an edit's
         "You changed it" and for Approve. Navy #1b2b4b for the analysis. Atkinson Hyperlegible
         for titles (76 px) and text, Caveat for the person's words, Source Serif 4 for the paper.
         An edit is the old words struck through in red and the new ones written beside them in
         the person's hand.
SHOTS:   (seconds; each chapter has a numbered tag, a title and a row of ten progress dots)
  0.0-  7.0  HOOK. The question card, in handwriting; "You decide. Your agent does the work.
             Code checks it."; the dock opens empty.
  7.0- 18.6  1 START. "You answer. Your agent asks." The agent asks which design fits; the
             cursor picks it. The read-back card "Before anything is written"; the person
             strikes "Demo Journal" and writes "Example Journal"; "Yes, write it"; "Written as you
             answered".
 18.6- 28.2  2 DATA. "Your data stay yours": the data locked in a folder the agent cannot open, a
             synthetic copy beside it; the smallest count to print, written in as 5; "A
             smaller count is held back".
 28.2- 40.2  3 PLAN. "Your plan comes first": the plan, its outcome chosen; "The plan came
             before the results"; "Later...", a deviation written in and "Declared in the
             paper".
 40.2- 50.4  4 ANALYSE. Navy. "Your agent runs the analysis": the forest plot, 3.84 (2.89 to
             5.12); the result card; 3.84 edited by hand to 3.9, "Edited by hand: the check
             fails".
 50.4- 63.4  5 WRITE. "and writes the paper": the page; 4,000 typed by hand turns red, "Typed by
             hand. Not from the analysis.", then "Linked to its result."; "You reword it. The
             numbers hold.": "described" becomes "mentioned", "Only the wording changed".
 63.4- 75.4  6 CITE. "You choose what to cite": two proposed works ticked, "Source stored,
             passage marked", "and more, from PubMed, Europe PMC and OpenAlex".
 75.4- 85.2  7 CHECK. Seventeen checks count in; teal on the beat; "Checked by code, not by
             AI", "The same answer, every time. Offline, with no model."
 85.2- 96.6  8 CO-AUTHORS. "Co-authors confirm each source": Ada Example's page, "Matches",
             "1 of 20 done"; her Word edits, in two paragraphs: the Discussion's wording taken,
             the Abstract's refused for its changed number, as `import` does.
 96.6-108.4  9 CHANGE YOUR MIND. The journal changed from "Example Journal" to "Demo Journal"; the agent
             asks "Replace the journal? Its limits will apply."; "That setting changed. Every
             other kept."; "Your words. Your plan. Your settings. Your co-authors' edits.",
             "Change any of them, at any time. The same seventeen checks hold the new version."
108.4-114.2  10 APPROVE. "Only you approve", "The submission pack follows, once every check
             passes."; Approve clicked; covering letter, manuscript and supplement fan out.
114.0-120.6  END. The emblem, the name, the tagline; "Ask your agent: Start a paper with
             manuscript-guard."; "Works with Claude Code and Codex · free and open source";
             "Scenes illustrated. The checks' findings are the worked example's."
BANNED:  as before: a terminal, a file path, a command or a {{binding}} on screen; glow,
         particles, glass cards; any claim not in the facts below.
```

## The facts the hero states, and what holds them

- The agent's question and its answers in a box: `docs/setup.md`, "With an agent tool": the
  agent puts each open question to the person, in question boxes where the tool has them.
- The read-back and "Written as you answered": `setup-conversation` in `docs/features.yaml`.
- The data kept from the agent, the synthetic copy, the smallest count: `vault`, `small-counts`.
- "The plan came before the results" and a deviation declared: G12 and `analysis-plan`. It does
  not hold that no data were looked at while the plan was written, so the film does not say so.
- The forest plot and 3.84 (2.89 to 5.12): `example/results/01_disproportionality.json`, held by
  `tests/test_videos.py`. A result edited by hand fails: `results-current`.
- "Of 4,000 reports" typed by hand and the check failing on it: `CARD` in
  `tools/readme_figures.py`, which `tests/test_docs.py` holds to what `check` prints. A
  rewording that keeps the numbers: `reworded`.
- The proposed works are the worked example's two fictional entries of
  `example/literature/references.bib`; proposing them: `search`; their sources and passages:
  `sources-gathered`, `passages`; the lookup and a retraction flagged: `lookups`. The film shows
  no lookup's result: the example's lookups hold a record for its one real DOI only.
- Seventeen checks, "by code, not by AI": the gates G0 to G16, one tick each in order, held by
  `tests/test_videos.py`; no gate imports the part that calls a model.
- Ada Example's question, facts and answers: the co-author page `checker build` writes, held by
  `tests/test_videos.py`; Word edits brought back: `word-roundtrip`.
- One setting changed and every other kept: `settings`; the agent asking before it replaces the
  journal: the plugin's hook asks before `set` replaces a declared journal with another
  (`set_guard.py`), and lets a first journal through, so the film's first chapter declares one.
- Approve: `approvals` records who approved and when, and an agent can give neither. The
  submission pack follows once the checks pass: `build` writes the manuscript and supplement,
  the submission-pack skill the covering letter.

## The audit film, `audit.html` (103 s)

Asked on 2026-12-19 to show what the tool does for a referee and an editor, in three parts,
with the same dock: "You decide", "Your agent", "manuscript-guard".

```text
  0.0- 21.8  1 YOUR OWN PAPER. "Already have a paper?"; the real audit page, captured, under
             "Check it in your browser" and "Your paper is never uploaded."; navy: 170 numbers
             read, 56 found in the outputs, 72 only as a rounding, 22 not found (line 2 of
             docs/showcase/reports/submitted-docx.txt); "A report you can keep"; "Each finding
             a comment in Word"; "Or on a journal's own site": the page as a journal can serve
             it, "Which journal?".
 21.8- 84.9  2 A PAPER A JOURNAL SENT YOU. The envelope "In confidence"; "Your agent won't open
             it": the agent stops and gives the steps. "Your agent has to ask you": the hook's
             question, the cursor on No, "You run it yourself, on the page". "The journal's
             rules, typed once": the "For a journal" form, double-blind, the authors' boxes,
             "Copy a link with these rules". "Each finding, with its place": three lines of the
             showcase report, each with its quote. "References, looked up if you ask": "Sends
             what identifies each reference, and any trial's number. Never a sentence of the
             paper." "Your report, started":
             "Findings and their places only; the judgement is yours." "A second reading, on
             your machine": you and models on your own machine, each reading sealed. "For the
             editor: a report and a letter", tagged In progress. "The revision, beside the
             first": the showcase's submitted and corrected lines, and the authors' letter.
 84.9- 97.0  3 THE REVIEWS OF YOUR OWN PAPER. "Decision: minor revision"; text hidden in the file,
             quoted to read first; each change claimed, "Made" or "Not in the revision"; the
             marked-up copy.
 97.0-103.0  END. "For authors, referees and editors."; "Free, in your browser."; "Nothing to
             install. Your paper is never uploaded."; "The real audit page, on an invented
             paper. Other scenes illustrated."
```

What holds it: `docs/refereeing.md` for the stop, the hook (it asks, it does not block), the
references lookup (it sends what identifies each reference and each trial number the paper names,
never a sentence of it), the report draft's first line, the panel on one's own machine and the
editor's report (command line only, `editor-report` partial, so the film says "In progress");
`docs/audit-page.md` for the journal form, the link, the hosted page and the revision with the
response letter. `tests/test_videos.py` holds the counts, the findings and their quotes to the
showcase report, the revision and the marked-up copy to `docs/showcase/paper/submitted.md` and
`corrected.md`, and each manuscript-guard line to its entries in `docs/features.yaml`.

## The co-author film, `coauthor.html` (14.5 s)

Ada Example's page of the worked example, captured, in a browser window: "Each co-author gets a
page" (0-2.6 s). A crop of the Abstract; the cursor selects 3.84 and a card says it is traced to
the analysis's results: "Select a number, see what backs it" (2.5-5.6 s). A sentence that quotes
a source beside the question "Does the quoted passage say this number?", the value as printed
(2.6) and where it is in the source; "Matches" is clicked and "1 of 20 done" appears: "Each quote
beside its source" (5.5-9.7 s). "Save my answers" is clicked and a file of Ada Example's answers
travels to "You": "Their answers come back to you" (9.6-11.7 s). End card from 11.6 s: "Your
co-authors confirm the sources.", "One page each.", "Opens in any browser. Nothing to install.",
and "The worked example's own page, made for Ada Example."
