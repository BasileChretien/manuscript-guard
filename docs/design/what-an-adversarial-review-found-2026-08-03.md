# What an adversarial review found, 2026-08-03

Four reviews were run against the finished toolkit — security, Python correctness,
architecture, and an adversarial one that built a project and attacked it 56 ways. Every
claim below was reproduced against the code before anything was changed; several other
claims were rejected on the same test. The defects clustered, and the cluster is worth
naming, because it is the shape of mistake this kind of tool makes.

**Nine of the eleven fixed defects were a rule matching a shape instead of a value.**
`conventions.yaml` says in its own header that a pattern must be pinned to specific
conventional values, "because a rule matching `p < <any number>` would wave through every
reported p-value." Five rules broke their own file's rule:

| rule | matched | so this passed |
|---|---|---|
| `rate-denominator` | `per \d[\d\s,]*` | `12 per 83,214 patients treated` |
| `age-band` | `\d+\+\s*(?:years?)?` — unit optional | `enrolled 500+ patients` |
| `categorical-label` | `arm\|cohort\|grade… \d+` | `in the exposed arm 47 hepatic events` |
| `time-label` | `years?… \d+` | `over the study years 1204 reports` |
| `author-year-citation` | a whole parenthetical containing a year | `(Smith 2019, n = 412)` |

Each is now bounded to the magnitudes a label can actually have, and the last is marked
`audit_only`: it exists to read a document citeproc has already rendered, and in manuscript
source — where citations are `[@key]` and masked — it bought nothing and cost the gate.

**Three defects made the tool report less than it checked, or check less than it claimed.**

- `find_atoms` split on `\S+`, but `mask()` writes NUL to preserve offsets, and NUL is not
  whitespace. So `3.84[@smith2020]` was one run, the run contained NUL, and the whole run
  was discarded — the visible 3.84 with it. Any value written hard against a citation, a
  footnote, inline code or a pandoc attribute was invisible to G2. Two reviewers found this
  independently.
- The twelve gates sat behind `if contract_report.ok and load_report.ok`. A project with no
  results yet — the ordinary state at `design` and `analysis` — failed that condition, so
  none of them ran, and the run printed `0 failing, 0 warnings`. The stage-policy test
  asserting that an early project is not buried in failures passed *because nothing was
  checked*. It now has a companion that asserts G2 and G6 actually ran.
- YAML front matter was masked whole. Pandoc renders `title` and `abstract` from it, so the
  most-read part of the paper was outside every check. Rendered keys are now read; `lang`,
  `zotero` and the rest of the machinery stay masked. (Later: a `---` followed by a blank
  line was taken for the opening of front matter too. Pandoc prints it as a horizontal rule,
  with the prose after it, which went unread up to the next `---`. The build found the end
  of the front matter with a pattern of its own, and the two had to be made one: fixed in
  the gates alone, G2 read a `## Methods` heading that the build still stripped, and
  `p < 0.001` under it passed as the alpha chosen in advance. There is one pattern now, and
  `test_pandoc_agreement.py` holds it to pandoc's reading. Every reader also applies it to
  the text as written: the heading scan blanked HTML comments first, so a comment on the
  YAML's first line read as a blank one and the front matter went unrecognised. And nothing
  opened in the front matter closes in the body, as pandoc reads it: a `<!--` in a title ran
  on to the next `-->` in the body, and a fence opener in an abstract paired with a fence
  below, hiding everything between from G2 and the audit, and the bindings between from
  G2's binding checks. The masking, `explain`, G2's fence and binding readers and the
  heading scan all stop at `front_matter_end`; all but the binding reader also look for
  fences on each side of it. What is still open is under Known gaps.
  Later still: the one pattern counts a block only where pandoc keeps it as metadata, so a
  header opening on an HTML comment is not front matter at all, and pandoc refuses it; see
  "Front matter closed by `...` took the body with it" under Known gaps.)

**Two were the same value compared the wrong way.**

- `contains(quote, display)` is a substring test, so a ledger value of `3.4` was accepted
  against a verbatim quote reading `13.42`. The manuscript could then attribute an ROR of
  3.4 to a paper reporting 13.42 — a misquotation of a real source, which is worse than an
  unsourced number because it carries a citation and looks checked. G7 now requires the
  value as a whole numeric token.
- `_judge_string_number` matched a figure script's numeric literal to candidate atoms by
  digit string rather than by position, so `ax.annotate("OR 3", …)  # cf. Table 3` cleared
  the hardcoded annotation using the comment's structural `Table 3`.

**And three were about the tool's own claims rather than its logic.**

- `--submission` and `--stage submission` gave different verdicts, because G11's severity
  came from the raw flag while everything else came from the resolved stage. A project
  declaring `stage: submission` in `paper.yaml` — the natural thing to write when
  submitting — never had the review gate enforced by `check` at all.
- `no-digest` was a warning. A fragment with no sidecar is one no emitter wrote, and while
  this warned, a hand-written `results/national.json` with a fabricated estimate and
  interval passed `check --submission` cleanly. It is a failure from `analysis` on.
- `pip install manuscript-guard` shipped no recipes. They lived at the repository root and
  were resolved as `parents[2]`, which from `site-packages/manuscript_guard/` is
  `<venv>/Lib`. `manuscript-guard fetch STROBE`, the second command in the README's own
  walkthrough, answered `no recipe for 'STROBE'` for everyone who installed as documented.
  Recipes now live inside the package; downloads and generated profiles go to the project,
  never into `site-packages`.

The R emitter also wrote CRLF on Windows — `writeLines(x, path)` opens a text connection and
`useBytes = TRUE` does not change that — so an R analysis produced a byte-different fragment
per platform, and the digest that guarantees the fragment reported `results-edited` on a file
nobody had touched.

Every one of these has a regression test naming the escape it closes.
