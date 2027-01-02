# Known gaps, closed

What [Known gaps](known-gaps.md) held and holds no more, and why each mattered. An
open gap is not written here: it goes in that page, above its "Closed since" line.

- **`import` said that nothing had come back where a co-author had only changed how words are set
  (2027-01-02).** It reads Word's text as plain, so a species name put in italics was dropped, and
  where that was the only change the answer was "nothing came back", with exit status 0. Each place is
  listed now, as the source would write it. Found with a document that Word itself had saved.
- **`import --json` said nothing of what the document hides from its reader (2027-01-01).** It went
  to standard error alone, so a page that showed what a Word file brings had to run `screen --json`
  beside it. `screened` has it now, as `checker import` has it of a file of answers.
- **The assistant checked no paper with a round whose letter was not agreed to (2026-12-29).** `check`
  and `next` quote a reviewer's comment and a line of a script, so they were not run at all before the
  person said yes to every round, nor where the code was left out. They leave those findings out now,
  and say how many.
- **The language server read a LaTeX file on save only (2026-12-28).** Under "The language server
  shows `check`'s findings, and reads only G2's pass as the author types". A number typed in a LaTeX
  paper was said nothing of until the file was saved and the whole check had run. It is read as it
  is typed now, in its document, by the reader `check` uses, and what stops that reader is said
  where it stands.
- **`check` said nothing of most files that a LaTeX paper has TeX open on another computer
  (2026-12-27).** On Windows opening `//computer/share/a` signs in to that computer as the person,
  and a paper can come from somebody else. A picture and a file the text would hold were refused; a
  class, a package, a bibliography or its style, an `\includesvg`, a picture inside a definition and
  an `\input{{...}}` in the preamble were not, and the build ran TeX on them. LaTeX typed in a
  Markdown paper was handed to TeX the same way. Each fails now, whatever the command, in every file
  of the manuscript that TeX could read and in `references.bib`, whose entries BibTeX copies into one
  it reads, at every stage (`tex-file-on-another-computer`), and a build refuses before it starts
  TeX, with `--skip-checks` too. A name in running text, in `\texttt` or in an address passes. What
  TeX puts together itself stays in Known gaps.
- **`respond --sent` wrote a copy that was not what the journal received, and said nothing
  (2026-12-27).** Under "What a claim that a file was revised is held to is the file's text and the
  copy of it". A folder with no `results/` was taken, and its copy, over a good one if there was
  one, kept its bindings unfilled: they were read with today's values, so an honest claim that a
  result changed was refused. It is refused now, before anything is written, where a value the
  manuscript prints is in none of the folder's records, and so is `respond --open --sent`, which
  writes the same copy; the refusal names the values and where they come from. A paragraph's
  digest edited by hand in `submitted_paragraphs` was sealed again, and the finding that said
  the note was changed went away. Each is held to that paragraph in the folder now, whose files
  are the ones the note records, and one that differs is refused, not put right; so is a round
  whose points are on a paragraph and whose digests were taken out. And where two rounds record
  the same manuscript and the second note could not be written, the refusal said that nothing
  was, and the first round was: every note is worked out before any is written.
- **`build --json` said two things wrong of a manuscript written in LaTeX (2026-12-26).** What
  LaTeX left undefined in a box that is a file of its own went no further than that box's
  compile, so a paper whose checks passed was `sendable` while the box's PDF printed `?`, and
  `submit` refused it. It takes a reference inside a command of the author's own, since a plain
  one in such a box is refused. The paper is now not `sendable`, with the reference named
  (`undefined-reference`), as one written in Markdown and built with `--latex` was already. And
  where `--since` was given without `--marked-up`, `instead` offered `--marked-up`, which a
  LaTeX manuscript is refused too: it is offered where the project is read and its manuscript is
  Markdown. What the build prints is unchanged.
- **`submit --skip-checks` packed the last supplement where the new one could not be made
  (2026-12-26).** Where its supplement did not build, as while it was open in Word, `submit`
  said so and then packed the `supplementary.docx` the build before made, of another text, with
  exit 0. The preprint `deposit` for medRxiv said the same and staged the bundle without its
  supplement, with exit 0. Each now stops there with exit 2, with no pack made and no bundle
  staged. An earlier pack is left as it was, as wherever `submit` stops, and here `submit` says
  that it is one.
- **A send from another project was said to go to this one's models (2026-12-26).** The hook put
  `review ../second --run --yes` to the author with the models listed in the project it stood in
  as those the paper would go to. They are named as certain now only where the command opens with
  its one `review`, of this project; anywhere else, in a loop, a function or a script file too,
  they are said to be those listed here and now, which the command may change or not read.
- **An audit's own earlier report backed the paper's numbers (2026-12-25).** Under "Another file
  that repeats the paper's numbers is read as one of its outputs": what `audit` or `compare`
  had printed or written of the paper, kept in the folder `--against` names, was read as an
  output. With 45 in the paper and 46 in its results, the first audit named the 45, the second
  found it in the first one's report, and `--strict` passed. The desktop app offers three of
  those files. Each is now told by what it says of itself (`auditing.own_reports`), left out,
  and named among the outputs not read.
- **A code `audit` or `compare` gives directly to an item of its own report was in no list
  (2026-12-25).** Under "`serve` lists what the engine's source declares, and runs a command as the
  terminal would": `abstract-conflict`, `not-found` and about 100 more were in no list, so the desktop app's
  findings view could name no skill and no command for them, six of them things an audit
  gives to put right now. `tools/finding_codes.py` reads the items too, says where it cannot,
  and every such report the suite writes is held to the list. Each finding of `check --json`,
  `audit --json` and `compare --json` has its own `route`.
- **What was answered in Word in a round's document, or in the reference proposals, was
  written over (2026-12-25).** `review --suggestions` and `references --comments` each tell the
  author to open the document they write and answer in it, and run again they wrote over it: the
  changes accepted and refused and the replies typed there were gone, where they had not been
  imported first, with no word of it. Both now copy a document changed since it was written, as
  `build` does, and name the `import` that reads the copy.
- **The annotated copy prints a manuscript file's own front matter (2026-12-17).** The
  annotated build re-read each source whole, where the build strips its YAML block, so what
  pandoc printed from that block printed in the annotated copy and not in the manuscript.
  Pandoc kept the block's title over the one the build writes from `paper.yaml`, so a stale
  title left in `main.md`, which `check` only warns of, was the paper's title in the annotated
  copy and in a co-author's reading view (#1157). `annotate_assembled` now takes each file's
  block out once the file is annotated, found in the file as written as `assemble` finds it,
  and a number in the block is listed, in the copy's appendix and the view, as in the file's
  own header, which the paper does not print.
- **A citing sentence of a reviewer's report was read from a line opening on `>` (2026-12-17).**
  Under "`review --report-check` holds a reviewer's report to the works it cites, within
  limits": a sentence of the report's own hard-wrapped so that a line opened on `>` was read
  from that line on, as the audit cut a paper's sentences at every such line. The audit cuts
  there now only where pandoc opens a block (round 2 of #1114), so the citing sentence is the
  paragraph's whole, told on its first line, and the note that the line is read as the
  report's names each such line the sentence stands on.
- **The LaTeX output of a Markdown manuscript held no link to the code, and a manuscript
  written in LaTeX got no page (2026-12-16).** Under "Links to the code are written in the
  documents of a Markdown manuscript": `build --latex` and `submit --latex` wrote the Word
  build's links nowhere, and a LaTeX manuscript's build wrote no page, whatever `code_links`
  said. The LaTeX output now runs the Word build's figure filter, so pandoc writes each link
  as `\href`, a figure's after its caption, and its check that the LaTeX prints the
  Markdown's digits reads a figure's alternative text with the address beside it. A
  manuscript written in LaTeX gets the page, its rows in the order TeX prints them.
- **A braced citation key is read as words (2026-12-16).** Pandoc reads a key in braces,
  `[@{who-extraction:2020}]`, and the project's readers took the key's words for the
  sentence's: its "extraction" dated the data, and its digits were the manuscript's numbers.
  A DOI holding a bracket, cited as a key, is read whole only in braces
  (`@{doi:10.1016/S0140-6736(20)30183-5}`), so the braced form had to be read before a work
  could be cited by its DOI. The plain and braced forms are one grammar now,
  `text/citekeys.py`, which G7, masking, the co-author check, `audit`'s sentences and the
  rules that pass over a key read (DESIGN.md, "A work cited by its identifier is looked up,
  and its entry written from the answer").
- **The year of a citation typed as text in five more forms, its hint in `bind` and the
  annotated copy, and a cited work with no identifier named by its key (2026-12-14).** The
  2026-11-09 triage left them to fix, and Basile chose how (2026-12-14). Under "The year of
  a citation typed as text is read in the author-year forms only": G2's hint named the key
  of the work a typed citation may be in the plain author-year forms alone, and gave the
  generic hint to a year with a page after it, "(Name, 2018, p. 4)", a part opening with a
  lead-in and its comma, "(e.g., Name, 2018)", a name opening with no capital, Chinese and
  Japanese ones among them, LaTeX's tie, `Name~(2018)`, and a possessive, "Name's (2018)",
  read with its "'s". Each is read now (`gates.typed_citations`), by the reading G14 also
  asks whether a short form is a citation's author, so "(NIH, 2016, p. 4)" and "(e.g., NIH,
  2016)" owe no definition there either; a name in lower case is read only where
  `references.bib` holds a work by it from that year, since a lower-case word before a year
  is mostly no name, "(reports, 2018)". The lead-ins are a fixed list, one with a stop
  passed over in any case, "(E.g., Name, 2018)", and one with a capital and no stop only
  before another lead-in, so a first author is passed over for the second only where that
  one's name is spelled as a lead-in, "(See, Compare, & Lee, 2010)", and read in "(bell
  hooks, Smith, 2000)" and "(See, Smith, & Lee, 2010)"; and after one, a name with two
  capitals is read only with a comma before its year, so G14 still asks what SARS stands for
  in "(e.g., SARS 2003)" and says "SARS-CoV" is used before its definition (Basile,
  2026-12-14, rounds 1 to 3 of #1081). `bind` and the annotated copy gave the generic hint
  where `check` named the key; they give G2's, word for word. Held over generated inputs of
  every form (`TYPED_CITATIONS` and `LOWER_CITATIONS` in `tests/generated.py`). Under
  "Whether a cited work is still the one to cite rests on readings": where `references.bib`
  gives the cited work no DOI or PMID, its id is the first usable reading's own, and
  `references --explain` named it without `--readings`, so the next reader saw an earlier
  reader's choice; it names the cited work by its key there, and says why. What is left of
  the first is open under "The year of a citation typed as text is read for G2's hint by its
  first author's family name and its year".
- **A box set apart stayed in a LaTeX manuscript (2026-12-14).** Under "The boxes a journal
  prints beside the abstract (2026-10-28), what G4 does not read": `file: separate` was acted
  on for a Markdown manuscript built as a Word document only, and a LaTeX manuscript kept its
  box, which `check` noted (`box-not-set-apart`). The journal received the box twice, or not
  as the file it asks for. Basile chose how (2026-12-14): the box is cut from what every
  LaTeX route compiles and sends, the build's copy (its lines left blank), the submission
  folder's `manuscript.tex` and the LaTeX pandoc writes of a Markdown manuscript, and is a
  document of its own, `<id>.tex` and its PDF, made of the manuscript's preamble and the box.
  One that holds a cross-reference, a reference list or an environment it opens or closes
  alone is refused, beside a display and a citation; the note is gone. What is left is open
  under the same title.

- **Figure estimates (2026-12-14).** The 2026-11-09 triage left five misreadings of G3's
  `figure-estimates` to fix, and Basile chose how (2026-12-14). `def std(values):` was read
  as a call of `std`; a name Python's `def` or `class` defines is no call now. An `.Rmd` or
  a `.qmd` was lexed as R throughout, so "sample (" in its prose was a call and its Python
  chunks' bootstraps were missed; each chunk it runs is read in its own language, one quoted
  with `> ` as knitr reads it, for the numbers, the estimates and the bars alike, and its
  prose, its inline code and a block it only shows are not. A form feed parted a line for
  the finding's context and not for its line; it parts neither, in `figure-bars-*` too.
  `stripplot` was said where the script sets a seed, though seaborn jitters it from numpy's
  global random state; numpy's global seed settles it now (`np.random.seed`), and a
  generator's or the standard library's does not (round 1 of #1084). And `geom_jitter(position = "jitter")` passed,
  since any `position` counted as settling it; `position = "jitter"` or `"jitterdodge"`
  given to any geom is a jitter now, and so is `position_jitterdodge()`, each settled by a
  seed as `position_jitter` is. Held over generated R Markdown and Quarto scripts
  (`estimating_scripts` in `tests/generated.py`). What is left is open under "An R Markdown
  or Quarto figure script is read by the chunks it runs, as their fences say".
- **A reader's name in a printed command, as every shell reads it (2026-12-14).** The
  2026-11-09 triage left it to fix after F15, as the entry "The command printed for sealing
  quotes a reader's name for bash". The seal command `review --record` prints, the note on
  a reading whose edits are not written, and the hint for a missing design reading quoted
  the reader's name as plainly as a shell allows (`shell_words.word`): between single
  quotes where it held `"`, `$`, a backtick, a backslash or a `!` that is not its one last
  character, which cmd does not take, and as bash quotes it where it held an apostrophe
  too, which PowerShell does not read. A name that bash, PowerShell and cmd read alike,
  bare or between double quotes, is printed so as before; any other is printed as its
  reading is filed, `dr-bob-smith` for `Dr "Bob" Smith`, a bare word in each shell, by
  which `--seal` already found the reading; and `review --record` given that name writes
  the panel's spelling of the reader in the record (Basile, 2026-12-14). Two `%`, between
  which cmd fills in a variable it knows, a curved double quotation mark, which ends a
  string in PowerShell, and a character that does not print take the filed name as well,
  and so does a name that opens with a hyphen, which argparse may take for an option
  after `--reading`: `-bob` stopped the command with "expected one argument".
- **Three files a gate reads by another route, and the hooks beside a `paths` entry in the
  wrong shape (2026-12-14).** The 2026-11-09 triage left them to fix, under "The submission
  guard said nothing about a project it could not read". A figure's `.guard.yaml` and
  `.render.json`, `methods.lock`, a results fragment's `.sha256` and the copy of the
  manuscript a revision round keeps, saved in UTF-16, were a `gate-errored` finding worded
  as a fault of the tool, "could not run: UnicodeDecodeError" with no file named, where a
  review record was said in the project's sentence. Each is read as the project's files
  are, and the finding carries the sentence that names it; so does a `methods.lock` that
  does not parse, while a sidecar or a render manifest that does not parse still declares
  nothing, and a manifest the system will not open is still none. The first four are every
  file of the example that gave the older wording when each was saved in UTF-16 in turn.
  In a project whose `paper.yaml` has an entry under `paths` in the wrong shape, the hooks
  read no entry at all: with `results: output` beside an empty `figures:`, the write guard
  let an edit under `output/` through, an attester named under a `literature/` that another
  entry moves was not put to the author, and the note after an edit said nothing. The hooks
  read each entry that names a folder in text now and keep the usual name for the rest
  (`contracts.load_paths`); the note after an edit of the manuscript names its unbound
  numbers and says the sentence `check` stops on, with no number to name as well (Basile,
  2026-12-14). They read only `paper.yaml` for it, so an `authors.yaml` that cannot be read
  no longer leaves them on the usual names either.
- **A design's sections under their guideline's headings, a guideline's extensions by
  name, and a plan kept late (2026-12-14).** The 2026-11-09 triage left them to fix, and
  Basile chose how (2026-12-14). Under "Study designs and their plan sections": "Trial
  monitoring" answered a trial's interim analyses and "Measures" as the whole heading a
  disproportionality analysis's measure; "Risk interval", "Events of interest",
  "Definition of cases", "Case-finding", "Comparison", "Reference database", "Control
  group", "Background population" and "Signal definition" were not found, and
  "Cases/controls" found the controls alone and "Case/control selection" neither. Each
  section's words take those headings now (a slash names both sections where the heading
  ends there or goes on to their selection, and not before another word, "Case/control
  design", as round 2 of #292 had it), held over generated plans of every kind
  (`DESIGN_HEADINGS` in `tests/generated.py`). A guideline counted by the start of its
  name, so "STROBE-anything" counted for a cohort; it counts as its name, its name with a
  version, or an extension `data/study_types.yaml` names. Under "A frozen plan holds the
  plan of the first run, whenever that was": a plan written after results, or kept again
  after its copy was deleted, could not be told from one written first; the emitters see
  the results already on disk, the copy says it came late, and G12 warns
  (`plan-frozen-late`), as the vault's release does of a project that held results. Any
  change to the Deviations section, a word or a date, satisfied the check; a new entry is
  asked now: a paragraph or an item marked by a bullet or a number, compared by its words
  without their punctuation. A plan saved in UTF-16 with no byte-order mark was not said not
  to be UTF-8, and none of its headings was read; it is said, and read as UTF-16, in
  Japanese as in English (round 1 of #1078). What is left of both is open under their
  titles.
- **A router's models were one provider, and nine more of the review panels' records
  (2026-12-14).** The 2026-11-09 triage planned them as F15, under "Review panels and their
  records". A round read through OpenRouter by models of two vendors was warned of as one
  provider's (`round-one-provider`); a reading's family is now the vendor its model id names
  before its `/`, OpenRouter's names for a built-in provider's vendor are that provider, its
  `~` names for a vendor's latest model are that vendor, and Kimi is Moonshot's (Basile,
  2026-12-14). A remit about a chart review or medical charts
  had a model's pass of it said as figures not seen, and now asks for no figure. A
  superseded round kept its `round-one-provider`, `figures-not-seen` and `reading-unnamed`
  as warnings, which are history now; `reading-unsealed` stays, since its open majors still
  bind. A plain record that could not be read was listed in the submission manifest as "a
  record" and took the overrides of the named readings beside it; it is listed by its
  file's name, and they are listed. In the design rounds: a reading by a reviewer the panel
  does not list, and a round folder with no panel, were passed over and are said; a stale
  reading was superseded by a later one of its reviewer whatever the remit, and a plain
  record only by a plain one, and is now superseded by a later reading of the same remit by
  the same reader, a plain record's being who `reviewed_by` names; the digest a statistician
  signs takes the finding's `where`, `ask` and `overridden_by` where it has them, and an
  override signed without those its finding has is signed once again, its hint naming what
  the signature did not take; a named
  reading is found by its name folded as G11 folds it, so one filed under other capitals is
  read and two under one name are said (`design-duplicate-reading`), and a misfiled
  reading's override is not listed for signing; the remit is looked up under the round's
  lock; `review --design --digest` prints the plan's digest, `--files` is refused, and a
  project with no design round is told how to start one; and the plan sent and its
  `plan_sha256` come from one read, with the results read for the request refused if they
  changed meanwhile. What is left is the entry "Review panels and their records", of a
  local server's models with no vendor in their names.
- **`review --seal` passed over flags it does not take (2026-12-14).** The 2026-11-09 triage
  planned it as F15. It refused five flags, answered `--digest` and sealed nothing, and
  passed over `--verdict`, `--summary`, `--by`, `--remit`, `--files`, `--submission`,
  `--one-each` and `--yes`, sealing as though they had not been given: `--verdict pass`
  looked as though it set the verdict it sealed. It refuses each in words now, with
  `--design` too. What was left, the entry "The command printed for sealing quotes a
  reader's name for bash", is closed above.
- **Where the emitters read an input, and five shapes of a count in a deposited table
  (2026-12-14).** The 2026-11-09 triage planned them under F07. Under "The emitters": R read
  a relative input from its working directory where a file of that name was there, and
  Python always from the project root; both read it from the root, and refuse it in the
  same words where the folder the analysis runs in holds another file of that name, which
  the script's own reading opens (Basile, 2026-12-14). R recorded a path at `add_input` and
  digested the file at `write()`, so a `setwd()` between them digested another file; it
  digests the file declared. R listed the lockfiles in their case on Windows, and missed
  `Requirements.txt`; both match a name in any case there. Python expanded `~name`, so a
  project folder named `~raw` was read from beside the user's folder; both expand `~` alone
  or before a separator. On Windows one file spelt in two cases was two inputs; each name is
  recorded as its folder lists it. A path through a link was collapsed as text,
  `data/linked/../x.csv` recorded as `data/x.csv` where Linux and macOS read the file beside
  the link's target; the names up to the last ".." are resolved as the system resolves
  them, and a dataset of several files pinned before through either is refused until its
  author pins it again. Under "The custodian's minimum is read in the fragments, not in the figures": a
  count written "3 of the 412", beside its share's interval, with its thousands or its
  denominator's grouped, with a footnote mark "#", "‖" or a superscript letter past "ᵉ", or
  with its share or its denominator in the first column, went out in the deposit unread,
  and is read; and a decimal comma, "4 (2,7)", is two numbers where another cell writes a
  decimal point inside a count's or an estimate's brackets, "12 (3.5%)", and not where a
  date, a code or a section number alone writes one (Basile, 2026-12-14; #1075). What is left of each is open under its title.
- **LaTeX accents, glossary keys, and four small ones (2026-12-11).** The 2026-11-09 triage
  planned them as F19. Under "Left by round 2 of #452": the printed view lost the letter of
  a letter command beside an accent (`\L{}\'od\'z`), and printed a heading's title with
  its accents off (`\section{Caf\'e}` as "Cafe"); both are folded as the prose is. Under
  "G14 reads a name from the code by its shape": a key of `glossaries` or `acronym` with an
  underscore was reported as a name from the code; what is left is in that point. The
  methods review said "no stored copy" of a work whose only copy is its abstract; it names
  the abstract. "A ref in a reply to the reviewers is not held": `check` now refuses a ref
  there that names nothing placed or that the count cannot number; what is left is the entry
  "A ref in a reply the count cannot number is printed as typed". Under "Figure estimates":
  R's `rt`, `rchisq`, `rlnorm`, `rnbinom`, `rweibull` and `sample.int` are among the draws.
- **`impact` found the answers of the other groups by a file's name, and a header that
  repeats a column hid its first cell from the chain (2026-12-11).** The 2026-11-09 triage
  planned them as F17. A cited sentence or a value recorded its file's name alone, so
  `manuscript/main.md` and `manuscript/supplementary/main.md` listed each other's co-author
  answers in `impact`; each sentence records its path too, as `file`, outside the item's
  digest, so no answer already given is asked again. What is left is the entry "`impact`
  does not read a project's own items". A `decisions.csv` whose header
  names a column twice kept the last cell of the two, and an edit to the first left the
  chain's head as it was; such a record is refused.
- **Five of the build's pointers, staleness and messages (2026-12-11).** The 2026-11-09
  triage planned them as F08. "A range between two nums covers what the build numbers
  between them": a range written with two nums took in a table placed between its ends
  without a word; the author chose a note, so `check` names what each such range covers
  (`num-range-covers`), and what the note costs is an open entry of its own. "The other
  rendered keys in a manuscript's front matter are read by G2 and printed by nothing": a
  subtitle, a summary, keywords and the two short titles were dropped from the document in
  silence, and each is now a warning of `check` and of `build` (`front-matter-unprinted`).
  Under "Left by round 2 of #452": `build` set aside a stale `supplementary.docx` for any
  file in the supplement's folder, and now only where it has Markdown to build one from; a
  `docx-unreadable` from the live-field check was told the journal's review is blind, and
  is now told the document could not be opened; and with `--skip-checks` the count of
  failing checks was one short of `check`'s for each stale document, and is now `check`'s.
- **Six messages of the review panels and of reference currency (2026-12-11).** The
  2026-11-09 triage planned them as F15. Under "Review panels and their records": a reader
  named O'Brien left an unclosed quote in a design hint's command, and a design panel written
  as a YAML list raised an AttributeError; the name is quoted for a shell
  (`shell_words.word`) and the panel is refused by name. Under "`review --seal` goes on its
  own": the seal command put the reader's name in double quotes whatever it held; what is
  left of the quoting is in that entry. "An edit dropped when the document was made goes
  unmentioned": the resolution says the edit was not offered in the document. "The
  `currency-uncertain` hint, and the literature-currency skill's step 5": both said a third
  reading settles an `uncertain` entry, which it cannot; they name a person's decision and
  `--replaces N`. "Without `--readings`, `--explain` counts a missing work": the line says
  where the work is named. "`--replaces N`, where N cannot be used": a reading that cannot
  be read was called "replaced already", and an edited one was replaced without a word
  while G7 still failed it; each is refused as what it is.
- **The brief's limitations and a licence's page (2026-12-11).** The 2026-11-09 triage
  planned them as F13, and Basile chose both (2026-12-11). Under "What `communicate check`
  reads of a text, the brief and the graphical abstract": the limitations were taken only
  under "Limitations" or "Strengths and limitations", so a paper with "Limitations of the
  study", BMJ Open's "Strengths and limitations of this study", or its limitations in the
  Discussion under no heading, the example's among them, had none in its brief; the headings
  are a closed list now, and with none of them the Discussion's first paragraph that opens
  on a limitation is taken. Under "What `communicate build`, `status` and the sharing checks
  read": the data announcement linked `https://spdx.org/licenses/mit.html` for `mit`, which
  leads nowhere; the package holds the SPDX list's identifiers
  (`src/manuscript_guard/data/spdx_ids.txt`, derived by `tools/derive_spdx_ids.py`) and
  links the list's spelling. What is left of each is open under those two points.
- **A protocol's guideline, "3 of 412", an extraction dated tomorrow, and the hint of a plan
  not kept (2026-12-11).** The 2026-11-09 triage planned them as F14. Under "Study designs and
  their plan sections": a trial protocol that declares SPIRIT 2025 was told to declare
  CONSORT, and PRISMA-P or an abstracts checklist counted as PRISMA; the guideline of the
  design's protocol counts as itself and a checklist for abstracts does not count. Under "The
  custodian's minimum is read in the fragments, not in the figures": a count written "3 of
  412" was not read, and is. "'After today' is the machine's today": an extraction dated
  today in a timezone ahead of the machine's was refused there; both emitters give a day of
  grace, and refuse a date more than a day after today. Under "A frozen plan holds the plan
  of the first run, whenever that was": the `plan-not-frozen` hint told a plan that holds a
  NUL or is not UTF-8 that the emitter keeps it on the next write, and says to save it as
  UTF-8. What is left of the first, second and fourth is open under their titles.
- **Five of the emitters' and the tables' messages and digests (2026-12-11).** The
  2026-11-09 triage planned them under F07, and these five are the part of it done. Under
  "The emitters": a `.txt` input checked out with CRLF line ends read as `input-changed`;
  it is compared with its CR LF pairs folded each way too, a CR alone staying content
  (Basile, 2026-12-11). That row alone is closed there: the entry's rows on paths (where
  R reads a relative input, a path through a link, `~name`, the case of a path and of R's
  lockfiles on Windows) are open, and it keeps its `To fix.` "The Python emitter blames `paper.yaml` for any project it cannot load": the
  refusal says the project could not be loaded; the terms lost with a bad `authors.yaml`
  are open under "An authors.yaml the Python emitter cannot read costs it the project's
  terms". Under "A binding in emitted table text is found in its Markdown form only": *A
  literal brace*, `Composed.render` fills its template as `tables.rebuilt` and the R emitter
  split it, so `{{a.b}}` in a template is kept and refused as `binding-in-table`; *A hint
  meant for a typed number*, `binding-in-table` has a hint of its own; *A bare float caption
  or header* is told to compose it with `em.cell`, and `Emitter.table`'s docstring says the
  table's `digits=` rounds the body only.
- **A quote's ellipsis, a heading over a cited sentence, and a group library's keys
  (2026-12-11).** The 2026-11-09 triage planned them as F02. "An ellipsis set against a
  value hides it": `…14 per 100 000` did not state 14, the folded ellipsis's last stop
  reading as a decimal's, and failed `value-not-in-quote`; a value straight after two stops
  is now read (`literature.sources.states_value`). Under "An effect claimed on a weak source
  is read from words and PubMed's types": a heading with no blank line under it, and a pipe
  table's other cells, were read as words of the sentence they ran into, so "## Causes of
  liver injury" over a sentence citing a case report gave the note; the heading is taken off
  and only the cells that cite are read (`gates.weak_sources.own_sentences`). "From Better
  BibTeX 8, a key is taken as pinned only where a key of the user's own library can ask for
  the preferences": a paper citing only a group library's works failed every key as
  `citation-key-unpinned`, the export that reads the preferences naming no library; it now
  names the library that holds the key, in the whole-library fallback too, and the hint
  names Better BibTeX's preferences. What is left of the last two is open under their
  titles.
- **An author's error said as the tool's own, and `init`'s reading of a `.gitignore`
  (2026-12-11).** The 2026-11-09 triage planned them as F06. Under "A record of the tool's
  own failure holds what the scrub caught out of it, and no more": an error a command raised
  on purpose, of a class `main` did not name (`HarvestError`, `PackageError`), reached the
  author as "an error in manuscript-guard itself" and was recorded as a fault; any error
  class of the toolkit's own is now its sentence, said plainly and recorded nowhere
  (`crashes.on_purpose`). Under "`init`'s advice on an existing `.gitignore` and
  `.gitattributes` reads spellings, not git's rules": a `.gitignore` was read by a few
  spellings of its two lines, so `literature/`, `/build/**` or a nested `.gitignore` was
  asked for again, and a line a later `!build/` or `!literature/sources/*.pdf` undoes
  counted as present; the folders were `build/` and `literature/sources/*` whatever
  `paths:` named; and one sentence gave the reason for both lines whichever was missing. In
  a repository `init` now asks `git check-ignore`, for the folders paper.yaml names, and
  says a reason for each missing line. What is left, outside a repository and for
  `.gitattributes`, is the open entry of that name.
- **A box's words counted towards the main text's word limit (2026-12-10).** It stood under
  "The boxes a journal prints beside the abstract (2026-10-28), what G4 does not read": every
  section but the Abstract and the References was main text, so a journal that counts its
  Highlights apart held the paper to a count that included them, and its Keywords and
  declarations with them. A review of 8,105 words of body was reported at 8,351 against a
  limit of 8,000 (Drug_Japan D40). G4's count now leaves out each box the profile declares,
  the Keywords and the statements of the back matter, counts the boxes or the statements back
  in where the profile says the journal's limit does (`limits.main_text_includes`), and names
  what it left out in the finding that gives the count (`text.sections.measure`). What it
  still misses is an open entry, "What the main text's count leaves out is known by its
  headings".
- **Four of the hooks and of `next` (2026-12-10).** The 2026-11-09 triage planned them as
  F16. Under "The submission guard said nothing about a project it could not read": a folder
  under `manuscript/` named like a source, `notes.md`, made G11 report the system's
  `PermissionError` as its own and stopped `review` on an error it did not expect; the
  review's digests now read no bytes of a folder, which the gates that read text fail by
  name, and a panel's run refuses it in a sentence (`gates.review._bytes`,
  `panel.prompt._read`). "Tier 10 lists only the commands there are": at submission `next`
  now offers `deposit`, as a dry run of the release for Zenodo or of the preprint for
  medRxiv, and
  `communicate status` where paper.yaml opts in. "`binding-in-table` is routed to `bind`,
  which cannot touch emitted text": the code is routed to `check`. And "At `submission` the
  line says "Next: Have the review panel read the paper" every time": once a round is
  read the submission pack comes first; what is left of it is an open entry.
- **Three false alarms of `audit` on real papers (2026-12-09).** The 2026-11-09 triage
  planned them as F10, and the author chose each rule on 2026-12-09. Under "What `audit`
  reads of a LaTeX paper": `found 2 [1,3]` was read as an interval and no citation, so
  entries 1 and 3 of a Vancouver list were reported as cited nowhere; a bracket whose
  numbers are all entries of the list now cites them as far as an entry never cited goes
  (`auditing.references.enclosed_in`). Under "A table's totals are read in English, as
  partitions, a line at a time": a header repeated down a table was not read, so a second
  panel's categories were held to the first panel's n, a failure `--strict` counted; a row
  that gives the first header's column names now heads a panel, held to the n it prints or
  to none (`stats.shares.repeats`). Under "A flow is read from a list's shape only": a
  review's databases, registers and duplicates removed under "Identified" were read as
  three overlapping exclusions and failed under a PRISMA heading; the first items that add
  up to their stage are now its sources (`stats.flows.sources`). What each rule still
  misses is an open point under the same three titles.
- **A key on a line another gate quoted was printed (2026-12-03).** It stood under
  "Another gate may quote the line a key stands on": G3's `figure-source-text-number`
  quotes a figure script's line that types a number into drawn text, and with a token
  planted on such a line of `figures/forest.py`, `check` and `check --json` printed it
  whole, though the key's own finding never names one. What the tool prints is kept in CI
  logs and pasted into issues, and a key printed there is public. A finding now says a key
  in its message, its context, its hint or its subject as `[key withheld]` from the moment
  it is made (`findings.Finding`, `sent.keys.withheld`), so nothing that prints a finding
  prints one: the text, `--json`, a CI job's report, a hook. The audit's page was named here
  too, and what `audit` and `compare` say of their own was not withheld until 2026-12-24
  ("An audit printed a key" below). Every rule
  is tried on what a finding says, its word there or not: Twilio's key, found in a script
  that names Twilio on another line, was otherwise printed where G3 quoted its line
  (round 1 of #947). A key made from the context is made of what the gate said, and stays
  as it was. A subject is part of
  its finding's key in `--json`, and a token in the prose that G14 reads as a code name
  (`code-name-in-prose`) printed it there; it is withheld from the key too, and `SCHEME` is
  4.
- **Inside the desktop app's package, Stop left R running (2026-12-24).** Windows starts a
  program that is not the package's outside it, and takes it out of every job object its parent
  was in. So a cancel ended the command, and the app said the job was stopped, while the R
  script `verify` had started went on writing in the paper's folder; so it did after a crash of
  the app. A program that can run long is now put in a job object of its own, held by the
  command's process, before its first instruction (`process_tree.start`): the analyses, the
  LaTeX build and the installs. The LaTeX build had such a job, and took latexmk into it only
  once it had started, so what latexmk started before was outside it. What is left is the entry
  "On Windows, a program that can run long ends with the command that started it, within limits".
- **A key was printed where a quote was cut, beside our own words and before a full stop
  (2026-12-24).** It stood under "A finding withholds a key only where the key is whole in
  what it says", with one cause of three. A gate cut a line at 160 characters, or took a
  window of the text around a word, and only then was a key looked for: 106 of the 108
  characters of one were printed. A hint puts our own words around a value, ``terms: [...]``
  around a token G2 took for a number, and the rules, read on the whole sentence, knew no
  key there. And betterleaks, which reads code, ends 129 of its 221 rules where code ends a
  key, at a quotation mark or a space: a key before a full stop, a comma, a `]` or a `/`
  was printed whole. A text is now cut by `findings.cut` alone, which looks for a key in
  the whole of it, up to 4,000 characters away, and `tests/test_cuts.py` reads the source
  for any other way; each value is read by itself before the sentence is; and a key ends at
  any character that is no letter and no digit, and begins after one. The wider end is read
  in files too, so `key-in-script`, `package-key` and `deposit-key` find a key before a full
  stop in a comment or a README: 148,819 files of Python's library, of R's packages and of
  `node_modules` gave no find more. A key from the context stays the digest of what the gate
  quoted. A subject that held a key so written says `[key withheld]` and its digest now. An
  audit's item with no subject was keyed by the line as printed, so that two lines that
  differed in their keys alone had one key: it is keyed by the line as quoted, as in `check`.
- **An audit printed a key, and a number's key in `--json` held one (2026-12-24).** What
  `audit` and `compare` say is made of items of their own (`auditing.report.Item`), not of
  findings, and an audit's text, page and PDF print much from the report itself: a token on a
  quoted line, or in the name of a file a note is about, was printed whole, though the entry
  above said the audit's page printed none. An item now withholds a key as a finding does
  (`findings.withhold`), and each text a report is written as is read again a line at a time
  (`findings.lines_withheld`). A second way was open in `check` too: the subject of a finding
  about a number is the number in lower case and without its signs (`keys.statistic`), and G2
  and the audit both take a token with digits in it for a number, so `--json` printed
  `G2|unclassified-number|sk0123...`, which no rule knows for a key any more. A subject that
  holds a key is now left as typed, for the finding to withhold. What still names a key is the
  open point "What a finding says of a part of a key is printed".
- **What a picture says of itself was read as a citation (2026-12-02).** It stood under "An
  audited paper's tables and figures": the name of a picture's file
  (`![](figures/figure1.png)`), its title, its attributes, and its label where a backslash
  ends its line, pandoc's way of printing no caption, were each read as a citation, so that
  a figure no sentence cites passed as cited, a file named `fig3.png` pointed at nothing,
  and one named `figure2.png` above the text cited Figure 2 before Figure 1. The audit reads
  none of them now, nor a link's definition (the author, 2026-12-02); what it still reads is
  the open point "What a picture says of itself, and a link's definition, cite nothing in
  exact forms" above. `check` keeps its reading (G2's "A typed pointer is held to the number
  of a placement").
- **A link's definition was read as text (2026-11-28).** It stood under "G14 reads a
  definition by its shape": the mask blanked a definition's target, but its label and its
  title stayed, so `[ROR]: https://...` was a use of ROR, and a definition the text did not
  use again was not reported as unused; a title, `"Quiet Query Index (QQI)"`, defined QQI.
  Pandoc prints nothing of a definition, and G14 reads nothing of one now (Basile,
  2026-11-28, "Hide them"), nor do the readings that borrow its view, the novelty of a
  claim and the models named; the code names set one aside already. The definitions are
  read as pandoc 3.9 reads them (`text.link_definitions`): in a quotation, or in a list
  item of any marker pandoc reads, a bullet, a number, `#`, a letter, a roman numeral or
  an example's `@`, with a stop or brackets, as well as at the margin; a target on the
  label's line or the next; a title in quotation marks or round brackets, on the
  target's line or the next, read as `referenceTitle` reads one, over line breaks, with
  quotation marks of its own before a letter inside it, `"The "best" table"`, and round
  brackets to any depth; attributes where pandoc reads a block, on the line or the next;
  and none where pandoc prints the line as text, under a paragraph's line, with words or
  braces that are no attributes after the title, `"T" {1,2}`, or a bracket for the
  target. A footnote's definition is printed, and read as before. The link reader's labels
  and the marks `annotate` refuses in a definition come from the same reader, which for them
  takes more than pandoc outside a list item, as before (below), and the link reader takes a definition's bracket for no link's text where the reading finds one,
  so a definition on a list item's own line, `- [t]: #x`, which stood under "Some numbers
  are listed in the annotated copy's appendix and not marked in its text" (the fix-only
  round of #76), is found: a paragraph using it keeps its marks, and a number in it is a
  definition's. Round 1 of the review closed three points this entry first left open: a
  title across a line break, one holding quotation marks of its own, and an item marked by
  a letter or a roman numeral; it found too that a citation's bracket, `[@key]:`, had been
  taken for a label, which hid a definition the text gave after it. A reader of pandoc's
  citations answered it and read new shapes wrong in rounds 2 and 3, so a strict rule
  took its place: no definition whose label holds a `@` is hidden, nor one after it in its
  paragraph, up to a blank line or, under an item's line, the next item
  (`text.inline.hidden_definitions`), while the link labels and annotate take such a line at
  the margin or in a quotation where a definition's target follows the label. A comment
  after a title leaves no definition. For G14 a comment alone on its lines opens no block,
  no line straight under one that opens after anything else on its line and runs over a
  blank line is hidden, and a quotation's mark in a paragraph outside a quotation is its
  text (rounds 4 to 6). The link labels and annotate take a comment for a blank line and a
  definition under any line shaped like one, as they did before: one they missed was marked,
  and broken. The titles, the addresses in angle brackets and
  the brackets a target stops at are read once for each paragraph, from its end back, so a
  line of many pieces, `"a "a "a`, is read in linear time.
  Held by `tests/test_corruption.py::test_a_definition_used_only_in_a_link_s_definition_is_caught`, `tests/test_corruption.py::test_a_definition_after_a_citation_s_bracket_and_a_colon_still_defines` and `tests/test_robustness.py::test_a_link_s_definition_is_read_in_linear_time_whatever_it_opens`.

- **A span's text was read as a definition (the real-paper corpus, 2026-11-28).** It stood
  under "G14 reads a definition by its shape": a span's text in square brackets defined,
  though pandoc prints no brackets round it. The corpus's Markdown texts hold 1,596 spans
  in 31 of 57 papers, nearly all Word's highlighting, underlining and small capitals as
  pandoc writes them, `[...]{.mark}`, `[...]{.underline}`, `[...]{.smallcaps}`, and G14
  read 6 of them as definitions, of shapes such as these, made fictional: a short form
  highlighted after words that hold its letters, "the committee queried both [CQB]{.mark}",
  which gave CQB a second meaning, and a journal's name underlined after a title holding
  its letters, "Quiet Data Access: A Survey. [QDA Letters]{.underline}", which defined QDA.
  A span defines nothing now (Basile, 2026-11-28, "Span defines nothing"), as a link does
  not: each span's markup, found as `without_spans` finds a span, and a link to an address
  or a full reference in a span's text found as well, is taken out of
  what the definitions are read in, so its text is a use, and what stands round it or
  inside it is read as printed, "hazard ratio ([HR]{.mark})" and "[Central Quiet Board
  (CQB)]{.mark}" defining as before.
  Held by `tests/test_corruption.py::test_a_definition_made_a_span_is_no_definition`.

- **A link's text was read as a definition (docx-meta-2, 2026-11-28).** It stood under "G14
  reads a definition by its shape": a short form in square brackets defined, a link's text
  included, though pandoc prints no brackets round it. In docx-meta-2, a Word paper,
  "infrastructures like [EOSC](http://...)" defined EOSC as "emerging national and
  international data infrastructures like", and "[Data4lifesciences](https://...),
  [DTL](https://...)" defined DTL as "Data4lifesciences](": four false
  `abbreviation-redefined` findings, in `check` and in `audit`, where the glossary defined
  both. A link defines nothing now, whichever shape it takes (Basile, 2026-11-28, "A link
  defines nothing"): each link's markup, found as pandoc finds a link, is taken out of what
  the definitions are read in, so a definition beside a link is read as printed,
  "[European Open Science Cloud](https://...) (EOSC)", and no long form holds `](`, nor
  `][label]` by a label the file defines.
  Held by `tests/test_corruption.py::test_a_definition_made_a_link_is_no_definition`.

- **A front matter's `nocite` printed nothing (2026-11-28).** It stood under "G7 takes a
  `nocite` of every entry for what the build prints, as typed": the build stripped each
  file's front matter and wrote its own header, so `nocite: '@*'` warned of each uncited
  entry while the document printed only the works cited. The offline build and the LaTeX
  output now carry the files' `nocite` into their header, each document its own files', and
  the LaTeX folder's `.bib` keeps the entries it names. Pinned by
  `tests/test_corruption.py::test_the_offline_build_prints_the_works_the_header_s_nocite_names`,
  `tests/test_build.py::test_the_supplement_prints_what_its_own_files_nocite_names` and
  `tests/test_latex_from_markdown.py::test_the_latex_carries_the_nocite_of_the_files_front_matter`.

- **A long form read across a bracket it does not open defined its short form (row 4 of
  window C, 2026-11-24).** It stood under "A long form before its short form takes no letter
  from inside a bracket it opens": "(WSE1) and 20 (12%) had a second WSE (WSE2)" defined
  WSE2 as "WSE1) and 20 (12%) had a second WSE", and "20.6 mg (M1) to 21.5 mg (M2)" defined
  M2 as "M1) to 21.5 mg", which a second pair then gave another meaning. On the real-paper
  corpus such long forms gave 20 false findings and no true one. A long form that closes a
  bracket it does not open is none, unless the bracket holds the part its short form opens
  with, "warning score (WSE) at 1 hour (WSE1)" (Basile, 2026-11-24, "Keep WSE1, drop
  WSE2"), or a hyphen follows it and it does not hold the short form itself, "(TdT)-mediated
  dUTP nick-end labeling (TUNEL)": the corpus's first run without that second rule lost
  three true findings of that shape. The elliptical "at entry (WSE1) and after 2 hours
  (WSE2)" is read the way M2 is, since nothing in its brackets tells the two apart, and so
  defines nothing now. In the review of the pull request, the bracket came to be read from
  where it opens, its first item for the first rule and each item for the second, and a
  hyphen proper or a non-breaking one to count as the hyphen.
  Held by `tests/test_corruption.py::test_a_long_form_read_across_a_bracket_it_does_not_open_is_no_definition`
  and `tests/test_language.py::test_a_long_form_holding_an_unmatched_bracket_defines_nothing`.

- **A setext title whose value starts with `#` was refused, though it printed as the gates
  read it (2026-11-21).** It stood under "Two headings the build refuses that print as the
  gates read them", now "A heading the build refuses that prints as the gates read it". A
  `===` title opening with a placeholder whose value starts with `#`, `#1 ranked drugs`,
  was a heading as written and none to the gates on the built line, while pandoc printed
  it, and the build refused the document. The heading walk of #38 (13b7ea371) reads the
  built line as a heading too, and the document builds; found while pinning the entry.
  Held by `tests/test_corruption.py::test_a_setext_title_whose_value_starts_with_a_hash_is_built`
  and `tests/test_corruption.py::test_a_setext_title_whose_bound_value_starts_with_a_hash_builds_as_a_heading`.

- **No test ran the checker page's JavaScript (Known gaps F20, 2026-11-21).** The page a
  co-author is sent was checked by reading its template and by opening a built page in a
  browser by hand, so its storage, its download, its dialog, its clipboard and its keys were
  held by nothing, and a defect there would have reached a co-author and not the suite.
  `web/test/checker.mjs` drives a page built from the worked example in Chrome and in
  Firefox, served over loopback: an answer kept across a reload, and the page drawn and
  answering where storage throws; Save downloading the file of the page's name, holding the
  answers given; Save and Copy opening the dialog with that file in its box, and Close
  shutting it; Copy putting the file on the clipboard, and the box holding it where the
  clipboard is refused or absent; each status key recording its answer, an arrow moving
  between items, a key held with Ctrl, Alt or Meta recording nothing, and a key typed into
  the note box staying the note's. Chrome refuses the clipboard by its permission; Firefox
  writes on a click whatever its permissions say, so there the refused clipboard is a
  stand-in whose `writeText` rejects. It runs in CI's `web` job, on a ready pull request and
  on main, and not in pytest.

- **Three rules that read text were held by examples, not by generated inputs (Known gaps
  F05, 2026-11-21).** A rule no property holds passes a change that breaks a form its cases
  leave out, and CLAUDE.md asks for a generator, a property and a broken twin for each:
  - "A display without its leading zero is held by examples, not by generated inputs"
    (round 1 of #537, finding 5): no generator drew ".661" or "< .001", and no property
    read `derive_display`. `point_displays` draws each beside a value within half a unit
    of its last place, one further off, one more by a whole, one of the other sign and one
    on either side of a comparator, and `HARVEST_KINDS` a cell written without its zero,
    signed or not. A grammar that wants a digit before the point and a point read past,
    each in the emitter or in `harvest`, and a rounding that puts the zero back each fail a
    property. The R emitter is held by its cases still, an open point of its own above.
  - Under "A binding in emitted table text is found in its Markdown form only": no
    generated input held `binding-in-table` (round 1 of #557, finding 6). `table_braces`
    puts every text of `TABLE_BRACES`, an empty binding, one of a space, one inside a third
    pair of braces, one never closed, one broken over a line, one a brace short, in a
    table's caption, headers and cells, with a binding in each of the three every time. A
    pattern that wants a character inside, one that runs over a line break, one that takes
    in a brace before it, and a reading of the cells alone each fail the property.
  - Under "What `sync-sources` fetches from the web is held to the work's DOI or title":
    `matching.py` had a property for the head over a title (#595) and none for the
    evidence. `pdf_evidence` draws a PDF for each way the work's DOI or title shows it and
    each way a page near them does not, the work's DOI and the title each beside another
    DOI on the first page among them; a DOI read by its letters anywhere, a printed DOI
    taken for the work's where it begins with it, a title found inside a line, no metadata
    read, and another DOI on the first page refusing the work's beside it each fail the
    property.
  The readings `point displays`, `table bindings` and `pdf evidence` put the same inputs
  to the base's source (`tests/readings.py`).

- **A paragraph written straight under a heading went without an identifier (closed by #62,
  9211f9391; moved here 2026-11-21).** `# Methods\nWe did X.` is a heading and a paragraph
  to pandoc, and since the block started with `#` the paragraph carried no identifier, so a
  co-author's edits to it were never compared. `tag` now places the identifier after the
  heading line, and the import merges such a paragraph's rewording, as
  `tests/test_roundtrip.py::test_the_paragraph_under_a_heading_carries_the_identifier` and
  `tests/test_roundtrip.py::test_import_merges_a_paragraph_written_straight_under_a_heading`
  hold.

- **A farther heading run in after the nearer one was deleted in Word was merged (closed by
  #121, 3d53de0b7; moved here 2026-11-21).** `import` looked only at the block directly
  beside a paragraph as the source had it, so a co-author who deleted `### Design` and ran
  `## Methods`, above it, into the paragraph wrote "MethodsPapa..." even in an import of an
  unchanged document: a heading in the source as prose. The paragraph's identifier now
  comes back behind the heading's text, which is never the paragraph's own, and the
  paragraph is refused, as
  `tests/test_corruption.py::test_a_farther_heading_run_in_after_the_nearer_one_was_deleted_is_not_merged`
  holds; it merged at #119 (6fc8eeb21) and #120 (21b36d1be), and not from #121 on.

- **Two paragraphs that read the same after blocks that read the same were told apart by
  position alone (closed by #93, 59891a9f9; moved here 2026-11-21).** The record hashed
  each paragraph's text and the block before it, so "None." under a "# Funding" heading
  repeated in two places, with a copy of both added above them since the build, passed for
  the paragraph the co-author edited, and the edit landed in the copy. The record also
  hashes the blocks without an identifier around each paragraph now, and the edit is
  written nowhere, as
  `tests/test_corruption.py::test_an_edit_to_a_repeated_none_does_not_land_in_a_copy_added_above_it`
  holds; it landed in the copy at #89 (a2452911e) and not at #93.

- **What is written to a pipe is UTF-8 unless Python was told otherwise, and two readers
  forgot that (2026-11-21).** `tools/panel_measure.py` read the command line's output as
  strict UTF-8, though its child inherits the environment: with `PYTHONIOENCODING=cp1252`
  exported, the child wrote cp1252 and the read raised at its first byte outside ASCII,
  before the failure it was reading could be said. It replaces such a byte now, and a test
  runs a child that writes one. And `test_a_pipe_is_made_utf8_unless_the_user_chose` and
  `test_the_hook_writes_utf8_to_a_pipe` in `tests/test_cli.py` cleared the two variables
  but not `-X utf8`, so under `python -X utf8 -m pytest` they failed with nothing wrong in
  the code: a red suite that says nothing teaches its reader to ignore it. They clear
  `sys._xoptions` now, as the test of the error handler did.

- **Tests that could not fail, or left a branch or a shape of Word undrawn (2026-11-21).**
  Points under two open entries above, and a third entry whole, each a test that held less
  than its rule, so that a rule broken there would have passed:
  - Under "The year of a citation typed as text is read in the author-year forms only": the
    rows of `tests/test_corruption.py` whose hint names no key did not check that the hint
    G2 gave before follows it, as the rows that name a key did; and `names_in_tex` drew no
    citation that matches no entry, so its check that the hint never says a work is missing
    could not fail. Every row checks the hint that follows now, and one naming no key
    checks it names none; the property draws in each example a name of the works from a
    year none has and a name none has from one of their years, and a hint that names a work
    of the name alone or of the year alone fails it (two `BROKEN` cases).
  - Under "A suggested edit that moves a claim says so in Word, edit by edit": nothing
    tested a recorded suggestion whose `written` digest is null, which `offered_of`
    refuses, nor a reply to a comment that carries a note, matched by that digest and not
    the finding's. A test of each, in `tests/test_suggestions.py`.
  - The entry "Some tests of the literature are narrower than the rule they hold", whole.
    A Zotero field in a returned document was drawn in one shape, its runs bare and its
    result in one run. `tests/test_roundtrip.py` draws it with Zotero's run properties, its
    result over several runs, both, a `formattedCitation` in its code, and as a
    `w:fldSimple`; each is named as a citation inserted in Word and its paragraph refused.
    The words beside a quoted value were drawn with each value once, between spaces, never
    inside a word and never glued to a script written without spaces: the properties draw a
    number twice and inside a word that holds it ("CYP3A14"), and each value glued to Han,
    Kana, Thai, Lao, Khmer or Myanmar letters on both sides, which it parts as a space does;
    a rule that takes the word holding the value out with it, or joins the letters on its
    two sides, fails them (two `BROKEN` cases). What they showed of a value with letters is
    the open entry "A ledger value is taken out of its quote once". And the names printed
    before narrative citations, handed to pandoc in hexadecimal on the command line (round
    3 of #296), were tested with Latin names only: a name in Japanese, in Greek and
    Cyrillic, with accents, and with a letter beyond the Basic Multilingual Plane is read
    as printed.

- **A BMC-style PDF paper was left unplaced (found fixed while pinning, 2026-11-21).** Under
  "A PDF manuscript (`audit paper.pdf`, `compare`) is read as `pdftotext` sets out its text":
  a paper whose Abstract is followed by a main text headed Background, Methods and Results
  with no Introduction, as BMC's journals set one, was read as a structured abstract with no
  Introduction after it and left unplaced, so a whole class of real papers had no Abstract
  against Results, no causal words and no G4 word limits. Since 564a1558f (#598) a
  structured abstract's parts end where one of their names comes again, and words under the
  Abstract's own heading make the heading after it the main text's: such a paper is placed,
  compared, read for causal words and held to the limits. Held by
  `tests/test_audit_pdf.py::test_a_structured_abstract_ends_where_the_main_text_names_a_part_again`
  and `tests/test_audit_pdf.py::test_an_abstract_of_words_then_background_methods_and_results_is_placed`.

- **A colon before a long form that a bracket after it defines made a second definition
  (2026-11-21).** "the latest of the CAPs: Content Acquisition Podcasts Plus (CAP-P)", as an
  education preprint of the real-paper corpus wrote its own, defined CAP a second time, as
  "Content Acquisition Podcasts Plus", beside CAP-P, and so reported CAP as defined as two
  things. The author's rule (Basile, 2026-11-21, "Bracket wins"): where a bracket defines a
  short form right after its long form, alone or in a list, "(CAP-P)" or "(CAP, CAP-T)",
  that definition wins over a colon pair or an equals sign's the same words could make
  (`_bracket_wins`). A bracket after the words that defines nothing, "(see the appendix)",
  leaves the pair as it was. Held by
  `tests/test_definition_shapes.py::test_a_bracket_after_a_colon_pair_s_long_form_wins`.

- **Docs and comments that no longer said what the tool does (Known gaps F03, 2026-11-21).**
  A sentence that says more or less than the tool does is believed by the author who reads
  it, and a Known gap that contradicts another is trusted for whichever is read first:
  - "A fence tagged with a language nothing can lex is read as prose", an entry of its own
    near "`em.cell()` launders whatever its parts are", repeated the entry at the top of
    Known gaps and contradicted it: such a block is reported unread (`code-block-unread`),
    as `tests/test_text.py::test_a_fenced_block_is_judged_as_code` holds. It is gone.
  - Under "Left by round 2 of #452": `classify._names_covering`'s docstring said that with
    D2 declared "PharmD~2~" is no term; it is `d2` declared or not, and the docstring says
    so. And ci.yml's comment on the r-interop job's setup-pandoc named
    setup-r-dependencies, a step gone since R came from conda-forge; it names the pinned
    pandoc the requirement asks for.
  - Five sentences of the docs pages (round 1 of #556 and of #550). `docs/teams.md` said
    that under Codex the hooks refuse `approve` and `sign`, and now says that until the user
    trusts them under `/hooks` the hooks do not run; that `authors.yaml` holds who signs off
    what, which a `roles:` key the author adds holds, as it now says, since the file `init`
    writes has none; and its warning on `literature/sources/` before a repository is made
    public now says that a new project's `.gitignore` keeps the copies out and which
    projects commit them. `docs/getting-started.md` said nothing had to be installed to
    check a paper, before the `uvx` route, which needs uv; only the audit page needs
    nothing, as it says now. And the README gave G0 its gate's meaning only; it says now
    that G0 also labels a file of the project that cannot be used (`schema-violation`).
  - Under "The brand drawings' test holds the SVGs, not the PNGs": two of its points had
    been closed by #561 and were still listed, the test refusing a shorthand `animation:`
    after the reduced-motion rule as well as `animation-name:`, and its comment naming the
    spark among what the still frame shows. `brand/README.md` still left the spark and the
    gate's tag out of the still frame, and names them now.

- **An input past a stop was looked for beside the entry, not where its file was imported
  from (round 1 of #716).** What a `\subimport{chapters/}{intro}` past a stop reached, and
  what chapters/intro.tex inputs past its own stop, `\input{methods}`, was looked for at the
  manuscript's root, so chapters/methods.tex was given the advice for a file nothing inputs
  in `audit` and warned of as `tex-not-input` by BUILD (check of #637). Each input past a
  stop, and each a skipped block holds, is looked for from the folder its file was
  imported from, as the tree looks for it (`structure.past_stops`,
  `structure.inside_blocks`).

- **A Word paper whose titles were typed had no Abstract, and an Abstract's number under a
  section of another name was not found (2026-11-11).** Of the twelve numbers the audit
  missed on 52 real preprints, half were missed because the Abstract was not found, and
  `abstract-not-found` was wrong in 79% of the cases judged. A Word paper with no heading
  style had a heading only where a title was wholly in bold, so "ABSTRACT" typed as a plain
  paragraph, "3. RESULTS" and "1. INTRODUCTION" were prose to `audit` and to `init --from`;
  a title typed alone on its line that names a section is a heading now to both, in bold or
  not (`text.docx.typed_heading_levels`, `from_word.typed_headings`), and what `init`
  prints counts the headings it made, where it said "headings: 0" after making 14
  (PsyArXiv fyxeq_v2). And an Abstract's number was looked for in the Methods, the Results
  and the tables alone, so one under "Participants", "Study design" or an appendix was not
  found; every section is searched now but the Introduction and its material, the
  Discussion, a conclusion, a summary of the paper and the back matter, and no note (round 1
  of #641: searched wider at first, a footnote's citation and an "Author summary" counted as
  reports), and the finding says so. See "A Word paper's typed titles are headings only by
  a closed list of names" and "The Abstract is held to the Results by weak membership".

- **An Abstract's identifier was never found, nor a number under a "Method" heading
  (2026-11-11).** Two preprints of the real-paper corpus. The audit reads an atom with
  letters whole, "v8", "rs75015950", "chr15", and looked for it among the bare numbers of
  the Methods, the Results and the tables alone, so each was not found beside the same
  word in the Methods (pharm-epi); it is looked for now among the words there as well, as
  printed, stops, brackets, emphasis marks, quotes and a possessive aside, and at a colon
  too ("chr15:1234"), and never by the number it holds. And a heading was the Methods
  only where it held "methods", so a paper whose Methods are titled "Method", as APA
  titles them, or "Methodology" had none, and the Abstract's numbers reported there were
  not found (cs-lg). `names_methods` takes a title that is "Method" or "Methodology"
  alone too, numbered or with "materials", and nothing more: read anywhere in a title, the
  word made "Performance of the proposed method" under "Results and discussion" a Methods,
  and the Results no longer the Results (round 1 of #624). That holds for every reader
  of `methods_sections` (G4, G7, G8, G9, the audit) and G8's supplement. The finding
  also said "found nowhere the paper reports"; it says now where it was looked for, the
  Methods, the Results or the tables.

- **A known word with a dot inside was never matched (2026-11-10).** #615 wrote that
  `--known L.AS` could not hold "L.AS", which G14 read as "L" and "AS". #612, merged beside
  it, reads a short form with a stop inside it whole, so the known word now matches it, and
  "L.AS" is neither reported undefined nor asked for (checked on main after both merged).

- **A bold word that went on into its sentence across a line break was a label
  (2026-11-09).** G14 tells a statement's bold label from a sentence's first words by what
  follows the bold words, a small letter making them a sentence's, and it read what follows
  past spaces and tabs only. So "**Funding**" at a line's end, with "of the NHS fell" on the
  next line of the paragraph, which pandoc prints as one line, was a label, the paragraph a
  funding statement and its `NHS` not reported. What follows is read past a line break
  pandoc prints as a space, one with no more than one space or tab before it
  (`gates.language._SOFT_BREAK`); a hard one leaves the words on a line of their own, a
  label still, and so does a label with its statement on the next line, "The EPSRC paid".

- **A number after a link was read by no gate (2026-11-09).** The mask took a link's
  address up to the next space, the link's `)` and stop with it, and the link's target
  then ran on from its `](` to the next `)` on the line. In "Code is at
  [GitHub](https://github.com/a/b). Data (n = 1213) are deposited." G2 never saw 1213, which
  the build prints, and G8 read the two sentences as one, so a panel's quote of the second
  was placed in both (round 3 of #587). A link's target that is an address is masked now
  after its `(` up to its own `)`: brackets in the address one deep, a title in quotes or
  brackets, angle brackets round it, spaces between the brackets and the address. Its `](`
  is left, as before, so the reference census reads `[11](https://...)` as a link and not
  as citation 11 (and G14 read `[ROR](https://...)` through it as defining ROR, until a
  link came to define nothing, 2026-11-28). Any other link's target is
  found where it is typed, to its first `)`, so a binding in it is hidden with it,
  `[the code]({{repo}}/tree/v2.1)`, and it no longer runs on past that `)`; a `](` already
  masked, in a comment say, starts none.
  `tests/test_pandoc_agreement.py` holds the mask to what pandoc prints of each form; the
  shapes it does not read are under Known gaps.

- **A sign or a unit set beside a value in Word merged (2026-11-09).** Only a sign glued to
  a value was a change to it. "– 3.84", with a space, read as punctuation and merged, and so
  did a percent sign or a unit added after a value: each changes what the sentence claims,
  and `check` saw the binding intact. A sign or a comparison before a value with a space
  between, and a unit or percent sign after it added, changed or taken out, read as G2 reads
  a unit after a binding, now refuse the rewording, naming what Word shows and the value's
  key, and saying where to make the edit. What stays open is in "A value's unit is what G2
  reads as one" above.

- **The read-back read a binding as digits (2026-11-09).** A rewording was read back with
  each binding filled with digits, by a pattern of a tag stricter than pandoc's. With values
  that are words, `Samples <LLOQ in {{results.unit}} (see Table 2) at {{results.site}} and
  >ULOQ were redone.` printed as typed only because "(see" is no attribute's name; with
  "(see Table 2)" deleted in Word the merge read back as text, and pandoc printed "Samples
  ULOQ were redone.", words deleted with nothing said. The read-back now fills each value
  with what it prints and reads tags as pandoc 3.9 does (`roundtrip._pandoc_tags`: a name
  and each attribute's name a name, anything in a value, a closing tag and an instruction
  to the next `>`), held to pandoc in `tests/test_pandoc_agreement.py`; a rewording that
  makes a tag of the source's `<` and `>`, or leaves one open after an `=` or in a quote at
  the paragraph's end, is refused, with how to write the `<` in the .md. The paragraph
  before is still not read with it; see "A tag left open by the paragraph before" above.

- **What Word keeps outside a paragraph's text was never compared (2026-11-09).** A
  footnote's text is in `footnotes.xml`, an equation in `m:t` runs, a link's address in the
  relationships, and `import` read none of them: an edit inside a footnote or an equation, a
  changed link address, or a footnote deleted in Word left the paragraph's text as it was,
  nothing was merged, and the import said nothing had come back. Each paragraph's notes,
  equations and links are now read, tracked changes accepted (`docxtext.Block.beyond`), and
  compared by what they hold, since Word renumbers them on a save; a paragraph whose list
  differs is refused, naming what changed. A footnote is compared with the links' addresses
  and the equations in it, and a citation in one is read by its field's code, as the
  paragraph's own are (one the record does not know is the limit above, "A footnote
  holding a citation the build's record does not know"); a link inside a field is the
  field's and is not compared, so Zotero linking a refreshed citation to the reference
  list is no edit; a link
  whose words are its address, as Word's AutoFormat makes of one typed, is the paragraph's
  text; and an address is compared with its percent-escapes decoded and its bookmark, which
  Word may keep apart, after it. Word 16's own saves of a footnote
  edited with Track Changes off and on, a footnote deleted, an equation and a link's
  address edited, and the same document saved unchanged are the tests' documents. The
  refusal costs the edit, as "The refusal costs the edit" above says of all such markup.

- **The live build's reference list before a Zotero refresh took a deleted paragraph's
  identifier (closed by #120, found 2026-11-09).** Until Zotero refreshes it, the live
  build's reference list is one paragraph with no style holding the `ADDIN ZOTERO_BIBL`
  field and a placeholder, and DESIGN.md had the last paragraph, deleted without Track
  Changes, leave its identifier there and the placeholder's text written over it. An
  identifier on a block of a kind the build gives none of its own has been taken off it
  since #120, and the comparison build has the placeholder too, so the paragraph is
  reported deleted. Word 16 itself, deleting that paragraph, leaves the bookmark between the
  two paragraphs, where it names none; both shapes are held by
  `tests/test_roundtrip.py::test_a_paragraph_deleted_before_the_live_reference_list_is_not_written_over`.

- **What #565 left of `sync-sources`' fetcher and its network guard (2026-11-09).** Nine
  points listed under "What `sync-sources` fetches from the web is held to the work's DOI or
  title" above, each of which lost a copy, said the wrong thing, or let a link reach this
  computer's network:
  - An `http://` open location, as OpenAlex gives Europe PMC's, was dropped, and the work
    said to have no open copy OpenAlex knew of. It is asked as `https://` now.
  - A full text the author saved, recorded and not on this computer (a fresh clone), was
    fetched from the web and then refused, or filed beside theirs under another suffix. The
    web is not asked for that work now; for an abstract of theirs alone it still is.
  - Four paths had no test: a second-version record, two PDFs of the inbox that show one work
    and differ, the inbox's file left where it was after filing, a file over the size kept.
  - `--inbox <folder> --no-fetch`, the literature-verify skill's command, ended with Zotero's
    advice and no DOI links, which the skill's next step gives the user. It lists them now.
  - The name was resolved for the check and again by `urllib` when it connected, so a
    resolver that answered the two differently (DNS rebinding) reached this computer's
    network. A connection made without a proxy goes to the addresses checked, the
    certificate still held to the name, whatever `urllib` decides of the proxy; through a
    proxy, see the open point above. The review found that `urllib` reads a host other
    than `urlsplit` does where it holds a percent escape (`%31%32%37.0.0.1` is 127.0.0.1 to
    `urllib`, a name to the check), a user's name before `@` or a backslash, and that
    `no_proxy` was asked of the host without its port: such a link is refused now, and the
    port is asked as `urllib` asks it.
  - `own_network` let through 100.64.0.0/10 (carrier-grade NAT, Tailscale) and fec0::/10,
    and read a host written as a decimal, hexadecimal, octal or short IPv4 number
    (`2130706433`, `127.1`, `127.0.0.1.`) as a name. It refuses any address Python does not
    count as global, IPv6's site-local ones, which it does (`not ip.is_global` alone misses
    them), and 6to4's 2002::/16, which some Pythons do; a number is judged as the address
    it spells.
  - `ValueError` was caught over the whole search for a copy, so a fault in staging or in
    matching was said to be a link that cannot be read, and the work's other places were
    skipped. Only reading a link and making its request are caught now.
  - The guard had no test of `::ffff:127.0.0.1`, `0.0.0.0`, a numeric host, a name with one
    private address among public ones, the proxy branch, or a public address let through.
  - A journal's own label over the title, "SUPPLEMENT ARTICLE" (Clin Infect Dis, J Infect
    Dis), was read as a supplement's head, and the article refused. The heads are read with
    their words as far apart as `pdftotext -layout` sets them, "Author’s reply" with a
    typeset apostrophe among them, and a property
    (`tests/test_properties.py`) draws every label and every head in a drawn case and
    spacing; the old rule, and a rule that reads no head, fail it.

- **A statement run on from a bold label was read as prose (2026-11-09).** G14 knew a
  contributions or funding statement only by its heading, and a Word paper that runs it on
  from a bold label, "**Authors' contributions** JMD, BC, PMM and CD contributed ...", had
  each author's initials and each programme in capitals reported as an undefined
  abbreviation: 13 of the 100 warnings on one paper audited through the web page. Such a
  paragraph is read as the statement now (`gates.language._run_in_statements`).

- **A title in a span named nothing (2026-11-09).** Pandoc writes a Word title that is also
  underlined, highlighted or in small capitals with a span around its words,
  `**[References]{.underline}**` or `# [Results]{.underline}`, and prints the words alone.
  The heading walk took the span's block for the heading's and titled it "[Results]", and
  the reference list's rule read the brackets: so the audit cut a .docx's reference list,
  whose text holds no brackets, while G14 read the list of the same paper as prose, and on
  one paper with underlined bold titles 41 of its 100 warnings were the authors' initials
  and journals in capitals. A heading is titled as pandoc prints it now, a span its words
  (`text.attributes.without_spans`), so it names its section, the Methods to G2 included,
  and its words alone are counted; a title read elsewhere, the reference list's line under
  no heading, the title that ends that list and a glossary's, is read the same way. A .docx's
  text, which holds no Markdown, is read as it stands: brackets typed there are text. See
  "A heading in bold is not the Abstract" for what is left.

- **`audit --strict` counted no sum and no flow (#469 and #472, 2026-10-29).** When the
  audit first read a LaTeX paper and ran in sections (#463), `--strict` counted what it had
  counted before, a number in no output, a stretch not read and an audit that read no
  number, and the sums and flows were left to the pull requests after it. Until they came,
  a table whose categories did not add up to its total passed `--strict`, and a script that
  ran it to stop a paper let that paper through. It counts both now: a total off its
  counts, a count over the header's n and a small count the totals give away
  (`tests/test_audit_sections.py`,
  `test_a_total_off_categories_over_n_and_a_count_given_away_count_for_strict`), and a
  broken flow where it stands under a name for a flow.

- **G16 read no LaTeX manuscript (#427, 2026-10-23).** It read the Methods as Markdown, and
  of a LaTeX manuscript said only `not-read-in-latex`, a note until submission and a failure
  from then on. So a LaTeX paper's counts from the data checks were held to its Methods at
  no stage: before submission nothing said a count was left out, and at submission the
  paper failed for what G16 could not read, whatever its Methods said. G16 reads a LaTeX
  manuscript's Methods as they print now, and its supplement's bindings, in a file nothing
  inputs too (`tests/test_corruption.py`,
  `test_a_latex_manuscript_s_counts_are_found_in_its_methods_and_its_supplement`).

- **A stop in an HTML comment ended a sentence between two bounds (#225, 2026-10-08).** The
  sentences were read in the file as typed. In
  `It ran {{results.ror.ci_high}} <!-- was 7.02. --> to {{results.ror.ci_low}}.` the stop
  in the comment put the two bounds in two sentences, so the reversal passed, and pandoc
  dropped the comment and printed the interval backwards. And a stop with a comment typed
  against it, `{{results.ror.ci_high}}.<!-- checked --> The lower bound`, ended none, so
  the bounds of two sentences were compared. The sentences are read where the bindings
  are now, in the text with each comment blanked: a comment is white space to both.

- **Two intervals quoted backwards in one sentence were reported in an order that changed
  from run to run (#223, 2026-10-08).** The estimates and levels of a sentence were walked
  as a Python set, whose order turns on the hash seed of the process. Which intervals were
  reported did not change, nor on which line; `check` sorts by file and line, so two such
  findings changed places only where both were on one line, and two runs on one
  manuscript printed them in two orders, which reads as a change where there was none.
  They are walked in the order each is first quoted now. The generated reading of the
  order of intervals (`interval order` in `tests/readings.py`) compared them sorted, which
  hid this from the comparison under two hash seeds; it compares them as the gate gives
  them, and that comparison holds the order.

- **The audit did not count text a style hides (2026-11-07).** It counted as hidden only a
  run whose own properties hide it, so text set in a character or paragraph style that
  hides it, which Word hides as surely, was said to be none: the way a document most
  easily carries words for a model and not for its reader. It reads hidden text as the
  build does now (`hidden.read_hidden`), by Word's rules for the styles, and says too the
  text too faint or too small to read, zero-width characters inside words and words to a
  model; see "Hidden text is read in Word documents only".

- **A Word paper titled in bold was read as one text (2026-11-09).** `init --from` and the
  audit took as a heading only a paragraph in one of Word's heading styles, and six of fifteen
  papers had none: their title page, glossary, statements and reference list were prose to
  G6 and G14, the Abstract was never compared with the Results, and the report said nothing
  of it. On one such paper audited through the web page, 68 of its 100 warnings were names,
  affiliations, initials and journals in capitals. In a paper with no heading style, a
  paragraph wholly in bold whose words are a section's name is made a heading now, a
  structured abstract's parts nested under the Abstract (`text.section_names.section_levels`,
  which a PDF's lines are placed by too: a structured abstract's parts end where their order,
  background, methods, results, conclusions, starts again, as BMC's main text opens on a
  second "Background", and an Abstract with words under it whose next titles cannot be
  placed so is one paragraph), and the report says how the headings were read; see "A Word
  paper's titles in bold are headings only by a closed list of names".

- **An accent on a dotless i was read as italics (2026-11-05).** Better BibTeX writes í as
  `{\'\i}`, and with the braces gone G7 read
  `Sal\'\itez` by its longest command, the `\it` of italics, and "ez": a work whose one
  author both registries list as Salítez failed as by people none of whom wrote it
  (`reference-authors-disjoint`), and a title's "política" was "polica" when it was
  compared, searched for and held to another entry. An accent's argument is one letter now,
  `\i` and `\j` among them; see "G7 reads a .bib's TeX with the braces gone" above for the
  `{\i}` no accent is on.

- **The audit's report was read by no one (2026-11-09).** Basile, after auditing a paper of
  his through the web page: "no one will read the current output". Its sections that found
  nothing came first, a section each, and its 103 findings on the words took three lines
  each, one hint repeated under 90 abbreviations. The report says now what each check found,
  a line each, before the sections (`auditing.summary.checks`); a check that found nothing is
  that line alone; and the findings on the words are grouped by kind, each with its count,
  its first eight places and its hint once, or a hint at each place where they differ, as
  G6's rates do (`auditing.summary.grouped`). What `--strict` counts is never folded away:
  a number in no output, a total off its counts, an interval that differs from its
  counterpart are listed in their sections. `--details`, and a box on the page, give every
  section and every place in full; `--json` is unchanged.

- **A plugin left releases behind the tool was said nothing of.** A copy of the plugin
  installed once stayed at a release a month old while the tool was upgraded with pip, and
  its skills lacked `next` and the `guide` skill that the tool and the AGENTS.md `init`
  writes name. The session-start hook says so once now, with the commands that update the
  plugin; see "A stale command line tool is warned about, not prevented".

- **The journal's sharing policy was recorded and not read (Task 5, PR 3, 2026-10-29).** A
  profile held where each version of the paper may be shared, and a communication text could
  upload the accepted manuscript to ResearchGate unchecked. `communicate check` holds each
  upload to it now (`comm-sharing-not-allowed`, `comm-sharing-unknown`), and with no policy
  allows a link to the DOI and refuses an upload; see "What is said of the paper outside it".

- **A masked cell recovered by subtraction was not looked for (Task 3, PR 2, 2026-10-28).**
  `deposit`'s preflight called `gates.custodian.recoverable_cells`, which found nothing, so a
  bundle whose results let a reader subtract their way to a small count was deposited. It
  reads each table carried now, and G2 the tables, sums and flows the manuscript binds; see
  "A table's totals, and a count held back that they give away".

- **`audit` refused a LaTeX paper (Task 3, PR 1, 2026-10-28).** A `.tex` named was refused,
  and a folder of them had nothing to audit, so a LaTeX paper outside a project had its
  numbers, its tables and its references checked by nothing. It is read through its include
  tree now; see "Reading anything, and what needs no outputs".

- **`document-stale` blocked the build that would clear it.** At `internal-review` the
  gate fails, `build` refused while anything failed, and `--skip-checks` wrote
  `manuscript.UNCHECKED.docx` beside the stale document, which then went stale in its turn:
  a second finding no build cleared. The Word build now leaves `document-stale`, and only
  it, out of what it refuses for and of what names a document UNCHECKED, since the document
  it writes is the one that clears it; a checked build that writes `manuscript.docx` takes
  away the UNCHECKED copy of an older source; and a build given its name by `--output` no
  longer says the document is named UNCHECKED (`test_cli.py`,
  `test_a_stale_document_does_not_block_the_build_that_clears_it`). A LaTeX build writes
  PDFs, which clear no stale `.docx`, and still counts it. It left every `document-stale`
  out at first, so a stale `build/x.docx`, which no build rewrites, and `manuscript.docx`
  under a build that `--output` sends elsewhere were passed without a word: only the
  documents this build writes over in `build/` are left out now, the paper under its
  checked or UNCHECKED name where no `--output` is given, the supplement where there is
  one, the annotated copy for an annotated build (round 1 of #452;
  `test_the_build_sets_aside_only_the_staleness_of_the_document_it_rewrites`).
- **The submission pack lost an abstract and passed a document it could not read.**
  `**Keywords**` and `**Keywords.**`, bold with no colon as the abstract's own labels are
  written, went into `abstract.txt`; they end the abstract now, as a label with a colon did,
  and a sentence that opens with the word, emphasised, plain or all in bold, does not. An
  abstract heading inside a Div was looked for among the text's own blocks only, and the
  abstract was left out without a word: it is found inside a Div, to the Div's end, and
  where the gates read an Abstract section and pandoc reads no heading naming it, the pack
  says why `abstract.txt` is not written. And `build` exited 0 where the blind check could
  not read its own document (`docx-unreadable`): it exits 1 and says not to send it, as it
  does for a name it read (properties over `keyword_paragraphs` and `abstract_trees`).
- **A heading straight under a captioned `{{table.x}}` was printed inside the caption.** The
  build wrote the caption as a paragraph after the table, a heading on the next line does
  not interrupt a paragraph, and the document lost the heading G2 read. `render_table`
  writes a blank line after the caption, as the example leaves one.
- **The build styled only captions opening "Figure 1."** `figure_caption.lua` set "Fig. 1."
  and "eFigure 1.", which G2 holds as captions, in the body font. It takes the three forms
  now, a stop or a colon after the number as before (a property over `figure_captions`, with
  pandoc).
- **A minus sign in a PDF figure was not the hyphen in its sidecar.** A figure saved with its
  text kept as text (matplotlib's `pdf.fonttype: 42`, or an SVG) holds the U+2212 matplotlib
  draws before a negative tick, and a sidecar entry `"-1.0"` did not allow it:
  `figure-number-unbound`. G3 writes U+2212 as a hyphen in the figure's numbers, the
  results' displays and the sidecar's entries alike before comparing them, so either sign
  allows either; a number allowed only with the opposite sign is still another number (a
  property over `signed_ticks`).
- **A PDF figure whose forms named each other in a ring raised RecursionError.** The fonts
  of forms whose resources name each other, of two or more, or the page's own through
  another form, were followed until Python's recursion limit. `_fonts` reads each
  resources dictionary once, and lists the fonts found in the ring.
- **The skills, the README and a pack's manifest told an agent to run `check --submission`.**
  The submission guard holds that to the check it names and refused it in a failing project,
  so an agent was refused once before being told the other spelling. The project-setup,
  review-panel, submission-pack and word-roundtrip skills, the README, `docs/` and the
  `MANIFEST.yaml` of a pack assembled with `--skip-checks` write `check --stage submission`
  now, and `test_plugin.py` holds that no skill or page tells an agent to run the other.
  What the guard matches is unchanged, as decided (Basile, 2026-10-02); what still writes
  the old spelling is above.
- **An abstract `init --from` did not find in Word's metadata was set aside.** pandoc reads
  the Abstract style as metadata only straight after the Title, Author and Date paragraphs,
  and an abstract elsewhere on the title page went into the comment with it, its numbers
  read by no gate. `init --from` reads the document a second time with its styles
  (`docx+styles`) and, where that reading is the first block for block, puts the title
  page's paragraphs in the Abstract style in the section `# Abstract`, after any pandoc
  read as metadata. What it cannot match exactly it leaves as before (above).
- **The stop counted what an editor or the system leaves as a change.** Only hidden files
  and `__pycache__` were passed over, so Word's `~$main.docx`, there whenever the document
  is open, Emacs's `#main.md#` and `main.md~`, and Windows' `Thumbs.db` and `desktop.ini`
  counted, and the line followed a turn that changed nothing the gates read. Those names
  are passed over now, and compiled Python outside its cache with them, and a test holds
  that every name the reproducibility package leaves out as no one's work is passed over
  too. The list is the hook's own and not imported from `deposit/plan.py`, which brings in
  the gates, half a second or more at the end of every turn. A name with a `#` or a `~`
  inside it, `#1 notes.md` or `a~b.json`, is the author's and still counts.
- **A JSON file with the mark of UTF-8 in front was refused in the parser's words.** A
  results fragment saved as Notepad's "UTF-8 with BOM", or written by Windows PowerShell 5's
  `Out-File -Encoding utf8`, stopped `check` with "cannot parse: Unexpected UTF-8 BOM
  (decode using utf-8-sig)", where YAML with the same mark was always read. The mark is
  passed over in JSON too now, by `read_structured`, which every structured file of the
  project is read through. The bytes are not changed, so a digest of the file is as it was.
- **A headingless reference list knew two styles of entry.** Where no heading says where the
  list is, the audit knows an entry by its shape, and only a journal article in the
  numbered styles with a full stop before its year, or in the author-year styles with one
  after it, had a shape. A book, a chapter, a web page, an article online first, the BMJ's
  entry ("BMJ 2021;372:n71", no full stop before the year) and a Harvard entry with no full
  stop after "(2019)" were read as prose, and their years, volumes and pages were reported
  among the findings. Each is now known by an ending a caption or a sentence does not
  have: the BMJ's by a capitalised word that is no month's before the year, with the volume
  and pages and nothing after them but a note, as before; a book by "Place: Publisher;
  2019." and perhaps its pages; an article online first by its year, or "Published online"
  and a date, after the journal's full stop and then a DOI, a PMID or an Epub note; a web
  page, whose author may be an organisation, by "[Internet]" or "[cited ...]", by
  "Accessed March 5, 2021." and the address at the end, or by "Available at:" and the
  address at the end, perhaps with the date it was read; and Harvard's year by a title in
  capitals or quoted after it, where "(2019) found" is a sentence. The lookalikes the tests
  hold to being none include "Dec 2019;2:14." and "Accessed on 412 sites in 2019".
- **The audit took an interval after a comma-written value for a citation.** A bracket of
  whole numbers after a value is an interval where it encloses the value, and the value was
  read as digits with a point, so `12,5 [10-15]`, `1,204 [1,100-1,300]` and `45 % [40-50]`
  were filed as citations and their bounds never compared. A decimal comma and a spaced
  percent sign, a no-break space included, are read now, and a value grouped in thousands
  is read as one, with bounds that may be grouped too: `1,204 [1-3]` stays a citation,
  where a decimal comma's reading would take 1.204 to lie inside it.
- **The audit masked HTML comments in Word and figure text.** A `.docx` and a figure print
  `<!--` as typed, but their text went through the mask Markdown does, so a paragraph that
  mentioned both markers hid everything between them from the comparison and from the
  tests of a statistic against its P. Their text is masked with every `<!--` made to open
  nothing, so the other regions, an address for one, are masked as before.
- **A .docx with no heading styles gave its reference list no end.** The cut ran from the
  paragraph "References" to the end of the body, and a figure legend, a statement or a
  table after the list was never audited. A list under a paragraph that is no heading now
  ends where `check` ends one under no heading in Markdown (`text/reference_lists.py`):
  at a caption of a figure, a table, a box or an appendix, at a back-matter title standing
  alone, "Funding" or "Figure legends", and at a table. A list under a styled heading runs
  on to the next heading, as one under `# References` does. What is left is above.
- **A subscripted index after capitals read as a term.** A term holding a subscript's place
  counted wherever any term does, after a capital among them, so "HR~2~" and "OR~2~" were
  `r2`, and G2 and the audit passed their numbers, where main reported them. Such a term
  counts now where a word opens, at a capital after a lower-case letter, or directly after
  another term, and not after a capital that ends no term: "HR~2~" and "OR~2~" are unbound
  numbers, and "CO~2~", "pCO~2~", "HbA~1c~", "ppFEV~1~" and "PaO~2~FiO~2~" names
  (`test_a_subscripted_index_after_a_capital_is_a_number`). "PharmD~2~" is still a term,
  above. Held there alone, a term the project declares lost the names that put capitals
  before it: with CO2 declared, "ETCO~2~", "PCO~2~" and "VCO~2~", which main read as CO2,
  each gave an unbound 2. A declared term holding a subscript's place counts after
  capitals as well, where nothing but capitals stands between it and its word's start; a
  built-in one does not, so "HR~2~" is a number and, with CO2 declared, "ETCO~2~" a name
  (`test_a_declared_term_with_a_subscript_after_capitals_is_a_name`). A project that
  declares R2 has "HR~2~" read as R2, as it would have had "HR2" typed.

- **"Methods: data sources" and "Methods of the study" were no Methods to G2 and G15.**
  `classify.METHODS_SECTIONS` took "Methods" alone or joined to another part's name by
  "and", so under such a title G2 reported a threshold the analysis chose as an unbound
  number, and G15 read no model's name. "Methods" followed by a colon, a stop or a dash and
  what the section holds, or by "of" and words, is the Methods now; a title that also names
  what was found, "Methods: main results", is not, as "Methods and results" is not
  (`test_the_methods_named_with_what_they_hold_are_the_methods_to_g2`).

- **A divisor after a space was not read after a binding.** Written, "mg kg-1" was read as
  its first symbol and said to differ from an emitted "mg/kg"; emitted, it was compared
  with nothing. A divisor after a space with its power below nought, typed ("kg-1",
  "kg^-1^", with a minus sign) or in superscript characters ("kg⁻¹"), is read now, among
  the symbols and the one-letter ones a power below nought tells from a word ("mg L-1",
  "µg m-3"), and compared as the same divisor after a slash, both ways
  (`test_what_the_unit_reading_gets_wrong_is_pinned`).

- **The plan's sections.** A heading "### Standard deviation of the dose" was read by G12
  as a Deviations section, since "deviation" anywhere in a title named them, so a plan with
  no word on what changed after it was agreed was said to have one. "deviation" after
  "standard" names no Deviations now; "Protocol deviations" and "Deviations from the plan"
  still do (`test_a_standard_deviation_is_no_deviation_from_the_plan`).

- **A test set with a middle dot for its point was not read.** "t(23) = 2·45, p = 0·40", as
  the Lancet sets numbers, was refused as a decimal comma is, so such a paper had none of
  its tests judged by the reading of a P against its statistic (G8, the
  audit and the literature check). A middle dot between digits is a point now, in the
  statistic, its degrees of freedom and its P, and a middle dot before a power of ten is
  still a multiplication sign, "6·8·10^-4^". Degrees of freedom with a thousands' comma,
  "F(1, 1,234)" or "df = 1,234", were read as two numbers and the test dropped; a comma
  that can be either is read the way that gives the test as many degrees of freedom as it
  has, "F(1,234)" as 1 and 234 and "t(1,234)" as 1,234, and where both ways do, nothing is
  read (`test_a_p_that_does_not_follow_from_its_statistic_is_found`). The decimal comma is
  still open, above. The P of an interval's sentence is read by the same pattern, so a P
  written "0·03" after an interval is read now, though the interval's own numbers with a
  middle dot are not (`stats/intervals.py`).

- **An escaped backtick opened a code span for G2's escapes.** `import` writes a backslash
  before every backtick typed in Word, and the pattern that paired backtick runs took the
  escaped ones for delimiters, so in `` (\` ROR \> 2 \`) `` the `\>` was read as a
  backslash code prints, and the threshold pandoc prints was an unbound number.
  `masking._code_spans` reads the runs once now: a backtick after an odd run of backslashes,
  outside code, is printed and opens nothing, the rest of its run opening as pandoc's does;
  inside code a backslash prints, so a run after one still closes the span, as pandoc
  reads `` `a\` `` (`test_an_escaped_threshold_between_escaped_backticks_is_still_a_convention`).
- **A part the paper placed by `\includestandalone` or `\subfile` was read loose.** A
  `standalone` picture was read under no heading and warned of as a file nothing inputs,
  and `\subfile` was refused, failing BUILD, though LaTeX prints both where they stand, as
  the maintainer asked to have them read (2026-10-27). Each command is now an input of the
  file it names (`commands.PLACED`), past `\includestandalone`'s options. A file in the
  `standalone` or the `subfiles` class is read past its preamble, opening the heading and
  the environments the command stands in at its `\begin{document}`, so a picture placed in
  a `figure` is the figure's; what its preamble loads, inputs, declares or comments is not
  the paper's, and its preamble and what follows its `\end{document}` are TeX's to pass
  over, so the submission folder writes its body alone in the command's place. What is
  still open, a part placed nowhere and the options the folder drops, is above.
- **A preamble's `\input macros` was not followed.** TeX's form without braces named no
  file to the reader, so an author's `macros.tex` was read as a file nothing inputs, warned
  of, its definitions unknown where they were used. In the preamble the name up to a space,
  a brace, a command or a comment is now the path, as a class's is read
  (`mask._BARE_PATH`), and a name the folder lacks is the distribution's as before
  (2026-10-27).
- **G2 read a typed `thebibliography` as prose.** Its years, volumes and pages were
  `unclassified-number`, where a Markdown project's reference list, which the build makes,
  is never read. G2's LaTeX view, which `explain` and `bind` read too, now blanks each
  reference list the reader records, a binding typed in one excepted; G6, G8r, G14 and the
  printed view already passed over it, and no gate needs its numbers read as the text's
  (2026-10-27).
- **"Table 2 in Supplement 1" was the main text's Table 2.** JAMA's form names its
  supplement by number, and G2 read only "in the Supplement" after a pointer as the
  supplement's, so such a pointer before the main text's Table 1 was cited out of order,
  and a journal profile that writes the form was `pointer-form-unread`. "in" or "of"
  "Supplement" and a number after a pointer now put it in the supplement, in Markdown and
  in LaTeX (2026-10-27).
- **A LaTeX quotation left open was not ended at `\par`.** A ``` `` ``` that nothing closed
  before a `\par` was closed by a straight `"` after it, which made the two paragraphs one
  quotation for G7. A `\par` TeX reads now ends the quotation as a blank line does; one in a
  comment or in what TeX passes over, and the letters after `\\`, do not (2026-10-27).
- **G8r read a claim within one line.** A claim whose verb and guideline a hard-wrapped
  source put on two lines, "prepared following the / PRISMA statement", was not read, and a
  guideline the paper said it followed went unreconciled with paper.yaml. A sentence now
  runs over single line breaks, in Markdown as in LaTeX, and stops at a blank line, before
  a Markdown heading or a table's row, and at a typed table's line ends, so that a table of
  checklist items is not one claim (2026-10-27). It ran from one item of a list into the
  next, so "- Outcomes were reported by sex" over "- STROBE flow diagram in Figure 1" said
  the paper followed STROBE: a line that opens with a list's marker (`-`, `*`, `+`, `1.`,
  `1)`) ends the sentence before it, and so does an `\item` (round 1 of #452;
  `test_g8r_reads_each_item_of_a_list_as_a_sentence_of_its_own`).
- **An accent command lost its mark in the printed view, and its word in G14's.**
  `Chr\'etien` printed "Chretien", so a quote copied from the PDF was not found by G13, G8
  or G7; and a word an accent command, a letter typed as a command or `\-` split was not
  read by G14 or G15 at all, so `co\-lor` was no American spelling and `logis\-tic
  regression` no model typed. The printed view now writes each accent command whose letter
  it reads as the accented letter, composed as Unicode composes it, and a letter typed as a
  command beside a letter it reads as that letter; the words view writes such a word whole,
  as LaTeX prints it, from where it starts, `\-` dropped (`words.folded`). The printed view
  already printed LaTeX's dashes and `\ldots` as the characters (2026-10-27). Where Unicode
  composes no letter of the two, `Erd\H{e}s`, `\'{x}`, `\t{o}` or `\v{J}`, the letter and
  its combining mark were both written in the command's first place, the view was a
  character longer from there on, and every stretch of the file after it was read one
  place off: a quote of the words after such an accent was not found. The mark now goes in
  the place after the letter (round 1 of #452). G14's message for a word it does not read
  says it holds an accent over no letter, the one case left, and no longer names `\-`.


- **G4 read the main-text files in path order, and the build prints them in another.** The
  build puts `main.md` first and sorts the rest by file name; G4 joined them as their paths
  sort, so an `abstract.md` beside a `main.md` written in `##` headings made the whole paper
  abstract as far as G4 could tell, over the abstract's limit, and an unclosed comment or
  fence at the end of the file it read first hid the next file's statements. `main_text`
  now takes the files in the build's order (`gates.numbers.printed_order`), as the paragraph
  record does (`test_g4_reads_the_main_text_files_in_the_order_the_build_prints_them`).

- **Two keys for one work went unfound where the file wrote the DOI or the title in TeX.**
  A DOI was compared as `references.bib` writes it, so `10.1000/abc\_def` and
  `10.1000/abc_def`, or a resolver's `%28` and `(`, were two works to G7; `sync-sources
  --from` looked for the PDF under `10.1000_abc__def`, and the registry lookup asked for the
  DOI with its backslash. A title's TeX accents were read as letters, `Caf\'e` as two words.
  `identifiers.normal_doi` now reads TeX's escape of `_`, `%`, `&`, `#` and `$` as the
  character and a printable ASCII character's percent-encoding as the character, for every
  reader of a DOI, and `duplicates.title_of` takes TeX out of a title as the registry lookup
  does (`test_a_doi_is_compared_as_it_is_registered_however_the_file_writes_it`,
  `test_a_title_in_tex_is_the_title_in_unicode`). A preprint and its article are still not
  found, above. A percent-encoded space, `%20`, was read as a space, and the DOI then
  called malformed: an escape is read as its character only where that character prints
  and is no space, so `%20` and `%7F` stay as written (round 1 of #452).
- **A placed part's preamble defined commands for the whole paper.** The commands a part
  that `\subfile` or `\includestandalone` places defines in its preamble, which TeX passes
  over, were told to every file of the tree: one defined there with delimited parameters
  had main's own command of that name refused, and a `\providecommand{\keywords}` made
  main's `\keywords` the author's. Only what the part's body defines is told now, and its
  preamble's input encoding is no longer the paper's (round 1 of #452;
  `test_a_placed_part_s_preamble_defines_nothing_for_the_paper`).
- **r-interop's R stood still while its cache was warm, and pytest might run under conda's
  Python.** The conda environment was cached on its package list alone; its key now holds
  the ISO week, so R follows conda-forge's releases as setup-r followed CRAN's. The tests
  run in a login shell, where the environment comes first on PATH: they are run by
  setup-python's interpreter, named, and the step prints which Python is first (round 1 of
  #452; `test_r_interop_s_environment_moves_with_the_week_and_pytest_runs_on_setup_python_s`).

- **G6's em-dash rate counted the dashes in a simple or a multiline table.** The threshold
  was measured on papers read with their tables left out, and a table pandoc writes from
  Word marks "not applicable" with a dash, so a paper with such a table warned for its
  cells. The `em-dash` rule now leaves tables out as the bold rate does (`in_tables: false`).

- **A number before a heading's name hid the reference list from G4 and G14.** "VII.
  References", "7. References" and "**References**" were read as typed, so G4 counted the
  list's words as main text and G14 read its authors' initials as abbreviations, where the
  recycling check, which reads the title as printed, set the list apart. `Section.
  is_references` reads the title as printed now (`section_names.plain`), and
  `NOT_METHODS_SECTIONS` takes a Roman number before a part's name as `METHODS_SECTIONS`
  does, so "III. Results" is set aside as no Methods. A later file's "# Methods" still
  loses to an earlier file's "Overview of existing methods", above.

- **An earlier paper's citation by author and year cut a passage the manuscript repeats.**
  "(Smith et al., 2019)" was three words the manuscript did not have beside its citation key,
  so the words before it, where fewer than a shingle, were not reported. Such a citation in
  parentheses is blanked before the earlier paper's words are compared, its line breaks
  kept (`recycling.without_author_year`): names with a capital, "et al." or "and" between
  them, a year with a letter after it, several joined by semicolons, "e.g." before and a
  page after; not a date, "(January 2019)", nor words in lower case before a year.

- **A display item counted only where a binding placed it.** A LaTeX figure placed with
  `\includegraphics` and captioned, and a Markdown figure placed by hand, `![caption](file)`
  alone in its paragraph, are numbered figures in the document the journal counts, and G4
  counted none of them, so a paper over a limit on display items passed. G4 now counts each
  display a LaTeX float's caption numbers, as G2's pointers count them, and a binding where
  no caption numbers its float, once a float however many pictures it places
  (`gates.journal.latex_displays`); and a Markdown image with a caption alone in a paragraph
  as a figure (`text.sections`). What is still counted by its bindings only, and the title
  page's count, are above.


- **BOUND.md read no LaTeX manuscript.** It listed nothing a LaTeX paper binds and warned
  (`package-bound-not-read`) on every LaTeX project. Its rows are read now by `bound_rows`
  (`deposit/bound.py`), from a Markdown file as `placeholders.parse` reads it and from a LaTeX
  one as the gates' reader does, each binding with the nearest heading over it and whether
  the supplement prints it; the warning is kept where a row stands past a part the reader
  refuses, and that row says no heading is known
  (`tests/test_ro_crate.py`).

- **A paper that declared no English heard nothing of its journal's.** Since `english_variant`
  became optional, G4 compared a journal's English with the paper's only where the paper
  declared one, so a paper spelt in British English and sent to a journal that asks for
  American was told nothing by G4, and G14 held it to its British majority. G4 now gives a
  note, `english-variant-undeclared`, where the journal's profile names `en-GB` or `en-US`
  and `paper.yaml` declares none: it names the English the journal asks for and says that
  declaring it holds the paper to it. It is a note and fails no stage, as the author decided
  (Basile, 2026-10-23): an English nobody declared is no rule broken, and the author is the
  one to say which English the paper is in. A paper that declares the other English is
  `english-variant-mismatch` as before. That nothing compares the journal's English with the
  one the paper's words are in is still open, above.

- **A LaTeX `\crefrange` cited nothing, and a range of `\ref`s cited its ends only.** G2
  said a figure that `\ref{a}--\ref{b}` or `\crefrange{a}{b}` took in, cited by itself only
  later, was cited out of order, and one cited only by a `\crefrange` not cited at all; the
  reader did not know cleveref's ranges and printed their labels as words. A range cites
  every display from its first end to its last now, as a typed one does in Markdown, and the
  floats of a `subfigures` or a `subtables` are one display, in the group's file or in files
  it inputs (corpus round, 2026-10-23, and fix round 1).

- **A dataset's name was not held to the record of data sources.** The name was meant to be
  the id of its source in `design/data_sources.yaml`, and nothing said where it was not: an
  analysis could read another source than the one the record chose, or name the chosen one
  otherwise, with every gate green. G12 now warns of a dataset the results declare whose
  name is none of the ids under `decision.chosen` (`dataset-not-chosen`), and names it and
  the ids chosen. The comparison of coverage is still open, above.
- **One file had as many inputs as it had spellings, and R and Python recorded it apart.**
  Python's `add_input` compared the text of the path as given, so a file declared by
  `dataset()`, which names it from the project, and by `add_input` spelt in full was two
  entries, and G1 reported a change to it twice. R's compared the text too, recorded the
  path through `normalizePath`, which follows links (a git-annex input is one), and wrote
  the full path of a file outside the project, where Python wrote "../" or stopped at
  `write()`; and a path R was given as a factor lost its `restricted` mark. Both now record
  an input once, by its path from the project with "." and ".." collapsed as text and no
  link followed, and mark it by that path (the review of 76880fc3, #392;
  `test_r_and_python_record_a_file_however_spelt_as_one_input_alike`). Read only as text,
  a path from the home folder, `~/proj/data/x.csv`, or one written through a folder that
  links to the project, as a home folder on a cluster can, was recorded as written, since
  the root is resolved (round 1 of #409). So `~` is expanded, and where the path as written
  leaves the project, the folder it is in is resolved and its name kept; an input is
  digested where the analysis read it.
- **A reply in Word with no author was listed again as a co-author's comment** (round 1 of
  #367), since the import's comment reader named such a comment "an unnamed reviewer" and
  the reader of replies did not. Said twice, it would now have been filed as a comment to
  answer. The import reads threads now (`filed_comments.threads_of`), and leaves out a
  panel's comment, and the replies in its thread, by its author and the digest of its words
  as Word holds them, which is how `suggestions.decisions` knows it.

- **A suggested edit beside emphasis, code or a link was not offered.** `import` merged an
  accepted suggestion as any rewording, rebuilding its stretch from Word's text, so an edit
  in a stretch that also held markup was dropped by `review --suggestions` rather than
  flattened at import. In a paragraph with an italic *P*, or one with no value and *E. coli*
  anywhere, that was every edit. An accepted suggestion is now written into the source where
  its words were, and only the rest of the paragraph is merged (Basile, 2026-10-20; "An
  accepted suggestion is written, then the rest is merged"). An edit inside emphasis is
  offered too, and the new words keep it.
- **The header's title was read by line, and the warning of two titles was wrong on any
  header but the plainest.** Nobody saw the warning until #165. Shown, it took what stands
  after the first `title:` in the block, at any depth and on that line alone, less every
  quotation mark and apostrophe at either end. So it warned of two titles that agreed where
  the header's had a comment after it, an apostrophe doubled between single quotation marks
  (`'Crohn''s disease'`), a quotation mark or a backslash escaped between double ones, a
  mark of its own at either end, a second line or a folded block, or an author's
  `title: Dr` above it; and where `paper.yaml`'s own was a folded block, whose closing line
  break YAML keeps. An author who made the two agree by copying `paper.yaml`'s line, as
  `init` types it for a title with TeX (`"IFN-$\\gamma$ release assays"`), kept the
  warning. And it said nothing of two that differed where the header's title began under
  its key, was written `title :` or `"title":`, or was written twice. The header's title
  is now read as its abstract is: by the key pandoc knows, its own or merged in, and the
  last of one written twice. Both are taken from the one composing that finds the header.
  The abstract had a second composing of its own, and the title was at first read from
  that: a header nested just as deep as the first composing could take, about 480 levels,
  then raised `RecursionError` out of the second, one call further down the stack, and
  `import` ended in a traceback where it had answered (the review of #168). The two
  titles are compared with their spaces, tabs and line breaks folded, and the warning
  names the line of the header's title. Pandoc is asked for the title it keeps from each header of the
  table that holds this (`AS_YAML_READS_IT` in `tests/test_corruption.py`), and agrees on
  every row but the one Known gaps names. `init` types a header for more titles as a
  consequence (Basile, 2026-10-04): one that begins or ends with a quotation mark or an
  apostrophe, `the patients'`, is held between the other kind. A title that neither kind
  gives back is still left without a header: one holding both kinds, or a backslash and
  an apostrophe, `TNF-$\alpha$ inhibitors in Crohn's disease`.
- **The warning of two titles was shown by no command.** Assembling compares the title in a
  manuscript file's header with `paper.yaml`'s and makes a warning where they differ
  (`two-titles`). `build` and `submit` printed what assembling found only when that held a
  failure, and `check` does not assemble, so the warning was made and nobody was told: with
  the title changed in `paper.yaml` and the header left as it was, `check` listed nothing
  and `build` printed the name of the document. That document carried `paper.yaml`'s title,
  the one meant, so nothing wrong was printed, while this file said the build warned. Found
  in the work on #162. `check` now gives the warning at every stage, from the gate that
  already refuses what assembling would refuse; the stage decides which failures are due,
  and a warning is not one. `build` and `submit` print what assembling warns of, once and
  before the document is made (Basile, 2026-10-04). `import` rebuilds a document already
  sent and says nothing of it, as before. How the header's title was read was left as it
  was then; the entry above is what became of it.
- **An abbreviated `--submission` was not seen by the submission guard.** argparse reads any
  prefix of an option that names one option only, so `manuscript-guard build --subm` was a
  submission build and `review --subm` a review at submission standard, and the guard's
  marker is the whole word: in a project that fails, `build --subm --offline` was let
  through by the guard. `build` then refused on its own account, as it does while anything
  fails; with `--skip-checks` it built, and that build is what the guard missed. Found in
  the review of #131 and true before it. No command reads an abbreviated
  option now (Basile, 2026-10-02): `build --subm` exits 2 with `unrecognized arguments:
  --subm`, and so does `--off` for `--offline`, which is the cost, paid by someone typing a
  short form by hand. No document, skill or test in the repository wrote one. The marker was
  not widened to the prefixes instead, because it would then have to be kept in step with
  the parser by hand: on `review`, `--su` already stands for `--summary` as much as for
  `--submission`. argparse's setting belongs to each parser, and on the top one alone it
  leaves every command abbreviating, so it is set by the class the commands are made from.
  `tests/test_cli.py` takes the commands that have the option from the parser and holds
  every prefix of the word to one rule, that a spelling read as a submission is one the
  guard's pattern matches; a second test fails for a command added with abbreviations on.
  Before any command, `manuscript-guard --vers` is an error too, though the message is
  argparse's for the missing command and does not name the option.
- **A backslash before raw markup was not read.** `<!--`, `\begin{x}` or `<pre>` after an
  odd number of backslashes is text to pandoc, and `import` writes what a co-author types
  in Word so: a `<!--` typed there comes back as `\<!--`. `_blocks` took it for an opener
  all the same, and where a `-->` followed further down the file, that paragraph and every
  one up to the `-->` went without an identifier. A co-author's next edit to them was
  dropped with "nothing came back"; since #69, `import` refused the rewording that typed the
  `<!--` instead, though it was safe to make. A `\<div>` in a paragraph did the same to that
  paragraph alone. An opener, a LaTeX `\begin` or `\end` and a block-level tag now count
  only where no backslash escapes them (`_backslashed`): an odd run makes them text, an
  even one escapes itself. Inside a comment or a verbatim element pandoc reads no escapes,
  so `\-->` and `\</pre>` still close them. Braces were left to #72, which merged with this:
  `_untagged` counts only unescaped braces, and `import` escapes a `}` as well as a `{`, so a
  lone `{` typed in Word, written `\{`, keeps its paragraph's identifier, and so does
  `\{\{results.x\}\}`, a binding typed as text (see "The writer and the tagger have to read
  an opening the same way").
- **Front matter closed by `...` took the body with it.** YAML, and pandoc, close a header
  with `...` as well as `---`, and the build's pattern took only `---`. It ran on to the
  next `---` line in the file, a horizontal rule, and the Introduction above the rule
  vanished from the document, from `import` and from G13, with no warning. The build now
  uses the pattern the gates use, which closes on the first `---` or `...` line, the file's
  last line included, and the line straight after the opening, where an empty header had
  run on to the next rule the same way. And it counts a block as front matter only where pandoc keeps it as
  metadata: a mapping, or nothing. A list or a sentence between two delimiters prints, so
  it is no longer stripped or masked. A header never closed before a later rule, with prose
  in it, is not YAML, and pandoc refuses the file. The build had stripped it into one that
  built without the Introduction. Now G2 and the build stop on it and name the YAML's
  error, as they do for any header pandoc cannot read. Leaving such a header in the body for
  pandoc to refuse was not enough: the identifier in front of its first paragraph made it
  prose, so the build printed the YAML as text, and a `# Methods` in it let `p < 0.001`
  pass G2 as the alpha chosen in advance. A header behind a byte-order mark or a blank first
  line is found too, as pandoc finds it, and tabs are expanded before the YAML is read, as
  pandoc expands them. Left in the body, such a header's title never met the two-titles
  warning, and G2 read its keys as prose.
- **A token straight after inline code stopped `import` for the whole manuscript.** The
  bookmark around a binding or citation is raw inline code, and against a code span's
  closing backtick its own backtick joined that run. Pandoc read the code and the bookmark
  as one raw span and wrote the code into the marked build as XML: `` `age<65`{{x}} `` made
  that build unreadable, and `import` exited 2 over a file the author had never seen. An
  empty comment now keeps the two apart, which the Word writer drops, so the paragraph
  still takes a rewording. And a marked build that cannot be read no longer stops the run.
- **G8 went quiet exactly when two keys had diverged.** It fires when two quoted keys hold
  the same value with different displays, so a duplicate was caught while it still agreed
  and missed once it did not — a paper could carry `ror.point` at 0.95 and `ror.abstract`
  at 3.84 and nothing said a word. `same_as` records the author's intent, and G8 fails when
  a declared pair disagrees. A declaration rather than an inference, because the question
  *is* about intent: `ror.point`, `ror.ci_low` and `ror.ci_high` share everything a
  heuristic could see and are supposed to differ. The limit is honest — it protects the
  pairs someone thought to declare — but a declared pair cannot drift in silence.
- **`p < 0.05` was a convention everywhere.** The same characters mean two things: where a
  paper describes its own method it is the alpha chosen in advance, and in the Results it is
  a finding. A significance claim the analysis never produced therefore passed the gate that
  carries the invariant. A rule can now be marked `methods_only`, and G2 reads the chain of
  headings enclosing each number — a chain rather than the nearest heading, because
  `### Sensitivity analyses` under `## Methods` is still Methods. Only G2 passes a section:
  a figure legend has no Methods section to sit in and its `p < 0.05` is a legend
  convention, so figure text and the audit keep every rule. One entailment: a display may
  now carry a comparator, since a reported p-value has to be emittable and "<0.001" is the
  honest rendering of a number too small to state. The value must be on the stated side of
  it — `display="<0.001"` on a value of 0.4 is refused.
- **`build --skip-checks` left a document that could pass for a checked one.** Revert the
  source afterwards and `check` passes while the stale `.docx` still holds the wrong
  number — the check and the artefact disagreeing silently, with nothing on disk recording
  which was skipped. An unchecked build is now written as `manuscript.UNCHECKED.docx`, and
  a submission pack assembled with `--skip-checks` says so in its own `MANIFEST.yaml`,
  which is the file whose entire purpose is to be the thing you can tell from.
- **Sidecar exemptions took a value with no reason.** `why` was optional in the code and
  mandatory in every message these gates print, so `- value: '1'` on its own exempted a
  number with no argument recorded anywhere. An entry without a reason is now ignored
  rather than honoured: an exemption nobody justified is one nobody can review.
- **`{{results.x}` was neither a binding nor malformed.** The loose pattern required `}}`,
  so a single missing brace travelled into the built document as literal text, in the place
  where a number was supposed to be. One typo, worst available outcome.
- **A `.jl` figure script produced an empty report**, which reads as "checked and clean".
  The lexer has no Julia entry; it now says the source was not read.
- **A point estimate outside its own confidence interval passed `check`.** `interval()`
  refuses it, and `interval()` was the only thing that did — the results fragment is a
  contract with three other writers (`value(bounds=…)` called directly, the R emitter, a
  hand-edited file), and none of them went through that helper. It is the one arithmetic
  error a reader catches by eye in the first sentence of the Results. Bracketing is now
  checked where every producer meets: at the fragment, by G2, along with an inverted interval,
  a bound of an estimate nobody published, and two bounds claiming the same end.
- **The reversed-interval check was disabled by restating a bound, and invented reversals
  that were not there.** The guard meant to keep the *first* mention of each end tested
  `value.bound in seen` while the keys were `"{bounds}:{bound}"`, so it never matched: the
  last mention won. "2.10 to 7.02, and a lower bound of 2.10 excludes unity" was reported as
  reversed, and a genuinely reversed interval that named its upper bound again went
  unreported. A false positive on ordinary writing is the worse half — an author whose only
  recourse is to delete a true sentence learns to distrust the gate.
- **One estimate could carry only one interval.** A 90% CI beside the 95%, or a credibility
  interval beside a frequentist one, is ordinary in a disproportionality paper and was
  inexpressible: `interval()` wrote one fixed pair of key names, and declaring a second pair
  by hand became a duplicated bound the moment bracketing started being checked — so closing
  that hole closed a door too. A bound now carries a `level`, `interval()` takes one and
  derives the key from it (`"90%"` → `ror.ci90_low`), and omitting `point` reuses the estimate
  rather than publishing it twice: two keys holding one number is what `same_as` is for and
  what G8 watches. Bounds are compared within a level and never across, because a 90% interval
  nested inside a 95% one is correct rather than a contradiction — in the fragment and in
  prose alike, since "3.84 (95% CI 2.10 to 7.02; 90% CI 2.51 to 5.87)" is one sentence and two
  intervals. The slug is derived identically in both languages, or a manuscript's bindings
  would depend on which language its analysis was written in.
- **The example's figure had a different digest on Windows and on Linux.** matplotlib writes
  an SVG through a text stream, so the same picture came out CRLF on one and LF on the other,
  and everything downstream hashes the bytes: re-running `figures/forest.py` on Windows
  invalidated the figure's own review record and its render manifest, and reported a change
  nobody had made. The committed manifest was therefore right only on the machine that wrote
  it. Exactly the trap `writeLines` set for the R emitter, in the Python path, in the example
  a new user copies from. The script normalises the file before recording it.
- **Supplementary material was welded into the manuscript.** There was no way to say a file
  was a supplement, so it went into `manuscript.docx` after the Discussion — counted against
  the journal's word and display-item limits, declared in that count on the title page,
  arriving as pages an editor has to find the end of, and impossible to upload to the
  "supplementary material" slot every submission system has. An author's only recourse was to
  keep the supplement outside the project, which is also the only place the gates cannot see
  it. `manuscript/supplementary/` builds as its own document, reaches the pack as its own
  file, is still read by every gate that reads prose, and is still in scope for review.
- **The pack answered "attach your completed checklist" with YAML.** It copied
  `reporting/*.yaml` and nothing else, which is a serialisation rather than a checklist. A
  table now goes beside the record — generated, so it cannot drift from the file the gate
  checks, and built from the *published* item list rather than the completion, so an item
  nobody answered appears with the answer blank instead of vanishing from what the journal
  receives.
- **`audit` reported a third of a real paper's citation markers as unexplained numbers.**
  Pointed at a submitted pharmacology paper — 580 numeric tokens, 94 output files — it called
  232 of them "not found in any output". Reading the list rather than the count: 25 were
  Vancouver citation markers (`rejection[1,2]`, each dragging the preceding word in, because
  an atom runs to the next space and only *author-year* citations had a rule); 29 were
  confidence intervals written as ranges, matched as a single string `0.72–0.82` against
  outputs holding the two bounds separately; 15 were `§3.1` section references, since only
  the word form was recognised and its number was undotted, so "Section 4.2" failed too; and
  14 were the ORCIDs and postcodes in the author block. Fixing those four took 232 to 151 on
  the same paper.

  The count was never wrong; it was unreadable, which is the same thing. A list where two in
  three entries are the tool's own noise does not get triaged, it gets abandoned — and the
  intervals are the sharpest case, because an interval is the paper's actual result and the
  audit was worst precisely there. What remains at 151 is mostly the paper's own vocabulary
  (`3-core`, `top-1%`), which is what `terms:` is for and is correctly reported as "this tool
  does not know these words".

  The same paper's supplements — still markdown, 1766 tokens — added one more: `n=8,393`
  written closed up is a single atom that no longer looks like a number at all, so thirty
  counts sitting in the outputs were reported unexplained. With spaces, `n = 8,393` is
  already two tokens and always read correctly, which is why nobody had noticed. A label of
  up to three letters is stripped before the number is read; 278 → 248 on those files.
  Deliberately *not* fixed there: forty-three four-digit-hyphen-four-digit tokens, which in a
  bibliometrics paper are ISSNs. They have the same shape as a plain range — that paper also
  writes `2000-3999` for a Scopus code band — so a rule for them would be a rule matching a
  shape rather than naming values, which is the mistake this file records six times already.
- **A claim published through the results file came out green.**

      em.value("conclusion", "The drug causes liver failure and should be withdrawn")

  resolved, passed every gate, and the annotated copy painted it *traced* — green, over its
  own key and "emitted by 01_disproportionality.json", the strongest reassurance that document
  offers — on a sentence the author typed into an analysis script and nothing verified. And it
  is the one route by which text escapes everything that reads text: the writing gate reads
  manuscript sources, and this sentence is not in one.

  Judged on whether the display carries a digit, not on whether it reads like a sentence — a
  rule about the shape of the text would be the wrong kind of rule. `label=True` already means
  "a name, not a measurement", so it is both the way out and a declaration on the record: a
  drug name or a cohort label stays green, because it really is traced to the analysis.
  Unlabelled prose is a defect in the annotated copy and a `prose-as-value` warning in
  `check`. A warning rather than a refusal, because the toolkit does not get to decide that
  keeping a name in one place is wrong.
- **A value printing display maths split its paragraph in Word.** Identifiers are given to
  the source before bindings are substituted, and a paragraph with `$$` in its source gets
  none. `em.value("model.formula", "$$y = 2.1 x$$")`, bound in the sentence that ends a
  section, put `$$` into a paragraph that had one. Pandoc gave the equation a Word paragraph
  of its own, and only the part before it carried the identifier. A co-author who swapped
  that part with the paragraph above had the whole sentence moved in the .md, exit 0, and
  `check` said nothing: the digit kept even the prose warning quiet. G2 now refuses a value
  whose display holds what, typed into the source, would have kept the identifier off the
  paragraph (display maths, a LaTeX environment or an HTML block tag), and a line break,
  after which a blank line, a fence or a `<div>` ends the paragraph. Leaving such a
  paragraph untagged was the other way, and it was not taken: the identifiers would then
  depend on the results as well as the source, and `import` reads them from the source.
- **A p-value of 3.2 × 10⁻⁹ was published as "0.00".** `digits=2` on any number smaller than
  half a unit in the last place gives a string of zeroes, and nothing objected: an explicit
  `display` has been checked against its value since round two, but a *derived* one was
  checked against nothing at all. So the one field a reader looks at first could carry a
  number that is not the number, silently, from a single ordinary call. A rounding that turns
  a non-zero value into zero is now refused, and the message says what to write instead.

  What to write instead had to exist first. `display="<0.001"` already worked; scientific
  notation parsed only as `3.2e-9`, which no journal prints — so an author wanting the value
  stated precisely had the choice of a programmer's notation or `digits=`, and `digits=` was
  the trap above. `3.2 × 10⁻⁹`, `3.2 x 10^-9` and `3.2*10**-9` are now readings of the same
  number, superscripts included, and each is still checked against the value it claims to
  render: `3.2 × 10⁻⁸` on a value of 3.2e-9 is refused, and so is `3.2 × 10⁻⁹` on a value
  of 3.2 — which would previously have parsed with `10⁻⁹` as a *unit*.

  Mirroring it in R exposed a live divergence in the cross-language contract: R's tolerance
  was computed from the mantissa alone, which the Python side had already fixed. R therefore
  accepted a display of `9.99e-6` for a value of `1.2e-6` while Python refused it. The parity
  harness missed it because not one of its cases carried an exponent — "both emitters have to
  be exercised on the same input, or mirrors is only a claim", written in that file's own
  comments, and true again.
- **`bind --apply` was all or nothing.** It replaced every literal that matched exactly one
  published value, in one go. But a match is a suggestion and never evidence — the gate
  refuses a number *because* it matches one, since nothing may pass by coincidence — so a
  `12` that happens to equal a published count while meaning twelve months of follow-up was
  applied along with the nine correct ones, and the only way to avoid it was to decline all
  ten and retype them. `--only manuscript/main.md:42` accepts one suggestion; naming an
  ambiguous one is refused rather than treated as permission to guess, and an unmatched
  selector is an error rather than a silent no-op. The command now also names every
  replacement it made — "replaced
  7 literal(s)" said nothing about which seven, and each of them rewrote a sentence.
- **The submission pack left out the response to reviewers.** `respond` wrote the letter into
  `build/` and nothing collected it, so a resubmission pack held the revised manuscript and no
  answer to the reviewers — the document a resubmission is judged on as much as the paper, and
  the only artefact whose claims G13 actually checks. It is generated at pack time from the
  revision records rather than read out of `build/`, by the same function `respond` calls: two
  renderers would drift, and the drift would be invisible because both produce something that
  looks like a letter. A stale letter is worse than an absent one — a checked set of claims
  and an unchecked document making them. The manifest now also says which submission the pack
  is, because "which version did the journal get" is a question about a round as much as about
  a checksum.
- **Two gates blocked the work and had no command behind them.** G11 refuses a submission
  until a panel exists and every reviewer has filed a record; G10 refuses until every figure
  has been read. Both asked for a SHA-256 the toolkit computed and never printed — G10's is a
  digest of the figure's *content*, so it could not be obtained at all. An author who reaches
  a gate and finds no way through does not hand-write the YAML; they reach for
  `--skip-checks`, and the gate has then made the project worse than having no gate.
  `review --record` and `--record-figure` write the file, fill in the digests, extend the
  panel (carrying a reviewer's remit into a later round), and leave the findings to a person.

  What they deliberately do not offer is a way to re-stamp a record after the manuscript has
  changed. That one flag would turn the review system into theatre: the digest is the only
  thing separating "somebody read this version" from "somebody read a version". Recording
  twice is refused and says to record a further round instead. For the same reason the
  verdict is required rather than defaulted — a record written before the reading is a claim
  that somebody looked — and a figure's checks are written `ok: false` with the question each
  one asks, so the file is a to-do list the gate reads back rather than a row of ticks.
- **R could not express an interval at all.** The R emitter had `value()` and no
  `interval()`, and its `value()` took no `bounds`/`bound`, so an R analysis published three
  keys that no gate could know were one estimate — `interval-reversed` simply could not fire
  on an R project, with nothing saying so. The results fragment is a cross-language contract,
  and a rule enforced on one side only is a rule an author steps around by switching language.
- **"According to the medical record" claimed adherence to RECORD.** The guideline names were
  matched case-insensitively, and several of them — RECORD, ARRIVE, CONSORT — are ordinary
  English words. The gate therefore warned about an unfollowed reporting guideline on the
  Methods section of essentially every observational paper: a false positive about the
  paper's own conduct, which is the fastest way to teach an author that this output is noise.
  Guideline names are published in capitals; the match now requires that casing.
- **The annotated figure sheet always said no values were exempt.** It read a
  `presentational` section; the sidecar's sections are `allow` and `allow_source`, and no
  schema, gate or example has ever written the other name. So the one page whose whole job is
  to show what was exempted claimed nothing was — including for the shipped example, which
  declares five axis ticks. Wrong precisely when it mattered, and untested, which is why it
  survived.
- **`fetch --save-url` wrote inside the installed package.** `_recipe_paths` falls back to the
  recipes shipped in `src/`, and `--save-url` wrote back to whatever it returned: on a normal
  pip install the command edited a file in site-packages — invisible to git, lost on upgrade,
  applied to every other project on the machine, a `PermissionError` traceback on a
  system-wide install. It also round-tripped the YAML through `safe_dump`, dropping every
  comment; in those files the comments *are* the licence reasoning. The URL now goes into the
  project's own recipe, edited line by line.

- **The emitter had no invariants.** `display` was returned verbatim, so one call could
  publish a fabricated estimate *and* a fabricated interval; table cells were `str()`-ed and
  compared to nothing, so "tables are emitted, not written" was satisfied by calling the
  emitter while the numbers stayed typed. A display must now render its own value, and a
  numeric cell must be a number. A composite cell — "3.84 (2.10 to 7.02)" — stays a string,
  but every *claim* in it must be a value the analysis published, with the manuscript's own
  classifier deciding what counts as a claim so "Age 18-44" is a label in a table for the
  reason it is one in a sentence. `em.cell("{} ({})", n, (pct, 1))` covers "n (%)", because
  an f-string reaches `table()` indistinguishable from a typed string and the API has to be
  the thing that tells them apart. Both are now in the R emitter too, and neither depends on
  it: see the section below on where the rule actually lives.
- **`script-newer` compared mtimes, and `touch` sets those.** The fragment now records the
  analysis script's digest. Fragments written before the field existed fall back to the
  mtime test, so an older project degrades rather than breaking.
- **Inline code and fenced blocks were masked but render.** Both are read now. The argument
  for masking them — not nagging a Methods section about `n = 42` — turned out to be an
  argument about READMEs: G2 reads `manuscript/` only. Word counting keeps its own answer,
  since "what would a journal count?" and "where is a digit not a claim?" are different
  questions that were sharing one mask.
- **A figure with no text layer was counted as checked.** matplotlib draws text as outlines
  unless `svg.fonttype` is `'none'`, so an SVG full of annotations read as empty — and
  because a figure yielding no atoms is also not "drawing numbers", the script's results
  check dropped from FAIL to WARN at the same time. Both halves, one setting. An empty text
  layer now fails, and a figure that could not be read no longer softens its script's check.
- **A raster beside a vector was skipped on the strength of its filename.** Render both
  honestly, re-render only the PNG from elsewhere, and the retouched figure went into the
  .docx while G3 read the correct SVG. `manuscript_guard.render.record()` writes a manifest
  of what one run produced, and the raster is skipped only when the manifest says the two
  came out together and both still match their digests.
- **The offline build applied no journal style unless `--csl` was given.**
  `manuscript-guard style` keeps the style the journal's profile names in
  `profiles/journals/styles/`, and the offline build formats citations with it
  (item 51). What is left: a style that is not in the CSL style repository, a build
  before `style` has been run, or a kept style edited since it was fetched still needs
  `--csl`; without it the build uses pandoc's default and says so.
