# The README's films: the spec

Storyline A of `STORYLINES.md`, "One question, all the way", chosen by the author on
2026-12-19, with a music bed (CC0). Three films share this look: `idea` (the hero), `audit` and
`coauthor`.

## The hero film, `idea.html`

```text
GOAL:    a researcher who cannot code believes they could take a question to a checked paper:
         the agent does the work, code checks it, they make the calls.
OUTPUT:  HyperFrames 0.10.50, 1920 x 1080, 30 fps, H.264 MP4 for the README's player.
TIME:    34.5 s x 30 = 1035 frames, the beats on the music bed's: its drums enter at 19.405 s,
         as "Checked by code" lands. The shots below are the first draft's; `idea.html` has
         them as built.
LOOK:    ground: the brand's paper #f6f4ee with a fibre noise at 3% (an SVG turbulence, fixed
         seed); pages #fffdf8. Ink #1d2840; muted #4b5568; rule #d9dde4.
         Teal #175f63 means "checked" and the agent; red #c9502f only for the one caught mistake;
         brass #e6c878 once: the Approve button and the emblem's fill on the end card.
         The analysis world is navy #1b2b4b with paper-white ink #f6f4ee and teal #5fb3a9.
         Display: Atkinson Hyperlegible 700, 88 px (8.1% of the height), tracking -1.5%.
         Body: Atkinson Hyperlegible 400, 36-44 px. The person's words: Caveat 700 (handwriting),
         92 px. The paper's own text: Source Serif 4 400, 34 px, as the co-author page shows it.
         Shadows: pages 0 24px 60px rgba(29,40,64,0.16); cards 0 10px 28px rgba(29,40,64,0.12).
         No glow, no gradient but the noise and a 6% radial vignette.
OBJECTS: the question card: an index card, 1100 x 520, radius 18, turned -1.5 degrees.
         The agent: a teal circle, 64 px, with the emblem's {{ }} crest in paper white.
         The question box: a page-white card, 940 wide, the question at 40 px bold, two answer
         rows 84 px tall, the first marked "Recommended".
         The plan: a page 920 x 640, "Analysis plan" at 52 px, four lines at 36 px.
         The forest plot: the worked example's own figure (example/figures/forest.svg),
         rebuilt at 1.8 times: log axis 0.5-10, a dashed line at 1 marked "no association",
         example-drug at 3.84 (2.89 to 5.12), its label as the figure prints it.
         The manuscript page: 1240 x 760, its title and the Results sentence of the worked
         example, in Source Serif 4.
         The cursor: a 64 px arrow, ink with a paper outline, entering from off screen.
MOTION:  arrive expo.out 0.5-0.7 s; camera power2.inOut 0.6 s; exits power3.in, 0.6x their
         entrance; springs at damping 0.75 (scale and position only). Words 70 ms apart, list
         rows 60 ms apart. Titles land and hold still. Data-motion-blur on fast moves.
SHOTS:   (seconds)
 0.0- 2.6  HOOK. The question card fills 57% of the width; the question writes itself in
           handwriting, letter by letter (1.4 s); "I've never written code." under it, 64 px.
 2.6- 5.6  ASK. The card shrinks into the person's message, top left; the agent's circle
           arrives and opens into the question box, "Which outcome should the study test
           first?"; the cursor clicks "Liver injury". Title: "You answer in plain words".
 5.6- 8.4  PLAN. The chosen answer widens into the plan page; its lines write in; the last,
           in teal: "The plan came before the results". Title: "Your agent plans it".
 8.4-11.6  ANALYSE. The camera zooms through "Method"; the ground floods navy; the forest
           plot draws: axis, the line at 1, the interval, the point, then its label.
           Title: "runs the analysis".
11.6-14.4  WRITE. 3.84 lifts off the plot and carries across; the ground floods back to paper;
           the manuscript page builds around it; 3.84 lands in its sentence, underlined teal.
           Title: "and writes the paper".
14.4-18.0  CATCH. Push in on "Of 4,000 reports": 4,000 turns red; a card: "Typed by hand.
           Nothing in the analysis backs this number." The agent links it; red becomes the
           teal underline; the card: "Linked to its result."
18.0-21.6  CHECK. The page slides left; seventeen checks tick teal down the right, 60 ms
           apart, each in plain words. Title: "Checked by code, not by AI", then "The same
           answer, every time".
21.6-25.0  CONFIRM. The page becomes the co-author's page (captured): a quoted passage, "Does
           the quoted passage say this number?", the cursor on "Matches". Title: "Co-authors
           confirm each source".
25.0-28.4  APPROVE. The brass button "Approve" fills the centre; the cursor clicks; the line
           "Only you can approve"; three pages fan out: manuscript, supplement, covering
           letter. Title: "Ready to submit".
28.4-33.0  END. The button's circle becomes the emblem's shield; the name wipes in beside it;
           "Every number traceable to its source."; "Ask your agent: Start a paper with
           manuscript-guard"; "Works with Claude Code and Codex · free and open source";
           at the foot, 28 px: "Scenes illustrated. What the checks find is what they find
           on the worked example."
BANNED:  a dark void with small things floating; glow, particles, mesh gradients, glass cards;
         a serif display; italic accent words; numbered labels; monospace caps labels; pill
         chips as decoration; everything centred; every element fading and sliding up; titles
         that drift after landing; three cards in a row; the logo in a corner; a terminal, a
         file path, a command or a {{binding}} on screen; any claim not in the facts below.
QA:      0.0 (the thumbnail: the question card, readable), 4.4 (the click), 10.8 (the plot,
         3.84 readable), 13.8 (3.84 in the sentence), 15.6 (the red 4,000 and its card),
         20.4 (seventeen checks, the title), 23.4 (the co-author's question), 26.0 (Approve),
         31.5 (the end card, every line readable at 360 px wide).
```

## The facts each card states, and what holds them

- "Which outcome should the study test first?" with two answers: the project-setup and
  analysis-plan skills put each decision to the author as a question, in question boxes where
  the agent has them.
- "The plan came before the results", on the plan and again in the checks: G12 holds that there
  was an analysis plan, and that a change to it after the first results is declared under
  Deviations. It does not hold that no data were looked at while the plan was written, so the
  film does not say so.
- The forest plot and 3.84 (2.89 to 5.12): `example/results/01_disproportionality.json`.
- "Of 4,000 reports" typed by hand, and the check failing on it: `CARD` in
  `tools/readme_figures.py`, which `tests/test_docs.py` holds to what `check` prints.
- Seventeen checks, "by code, not by AI": the gates G0 to G16; no gate imports the part that
  calls a model, and a test holds that.
- "Does the quoted passage say this number?" and "Matches": the co-author's page, captured.
- "Only you can approve": `approve` is put to the person by the plugin's hook.
- Manuscript, supplement, covering letter: `build` writes the first two; the submission-pack
  skill writes the letter.

## The audit film, `audit.html` (16.6 s)

The same paper ground. "Already have a paper?" in the person's handwriting, the showcase's
invented paper and its six analysis tables beside it (0-2.3 s); both drop into the real audit
page, captured in its light scheme, in a browser window 1,320 pixels wide, under "Check it in
your browser" and "Your paper is never uploaded." (2.3-5.6 s). A navy flood: "Every number,
against your results", 170 numbers read, then 56 found in the outputs, 72 only as a rounding,
22 not found, each counting up on a beat; the counts are line 2 of
`docs/showcase/reports/submitted-docx.txt` (5.3-9.4 s). The report's first page, "A report you
can keep" (9.0-11.6 s); the Word button, clicked, "Each finding a comment in Word" (11.5-13.4 s).
End card from 13.3 s: "Audit a paper you already wrote.", "Free, in your browser.", "Nothing to
install. Your paper is never uploaded.", and "The real audit page, on an invented paper."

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
