# The audit page runs in the reader's browser

A clinician, an editor or a referee who will not open a terminal can still run `audit`, on a
page served by GitHub Pages (docs/audit-page.md). It runs in their browser and uploads
nothing, and that was the condition: no hosted service (decided 2026-11-04), because an
unpublished manuscript, a referee's copy or health data must not sit on a server, most
publishers forbid uploading a referee's copy, and French health data needs certified
hosting.

Pyodide runs the wheel unchanged; its release ships every dependency built for WebAssembly,
`rpds-py` included. On a `.docx`, `audit` starts a program in one place only, pandoc, for G6
and G14 (`from_word._pandoc`), and pandoc publishes a WebAssembly build of each release. On a
PDF it starts poppler's `pdftotext`, in each order and with each word's place, and `pdfinfo`
for the Author field, from three modules (`auditing.pdf`, `auditing.pdf_layout`,
`proof.reading`), each through `subprocess.run`. The page runs poppler 26.11.0 built for
WebAssembly, the npm package `@ai-ecoverse/wasm-poppler` pinned by its SHA-512 (Basile,
2026-11-26, after a trial on 20 papers of the robustness sweep: its text was native poppler
24.04's in layout order on 17, and the findings the same on 14 but for the version named).
Rather than a seam in each of them, the page gives Pyodide the two programs as a
computer has them: a file of each name first on PATH, which `shutil.which` finds, and a
`subprocess.run` that runs either in WebAssembly, in a fresh instance each time, and gives
back what it printed as `subprocess.run` would (`web.program_runner`). The code that reads a
PDF is then the command line's, unchanged, and gives each program the arguments it gives it
on a computer. So the package has three places for a page and no more: `from_word.runner`,
which runs pandoc another way where it is set, `lookup.http.default_transport`, which sends
one XMLHttpRequest under Pyodide, and `web.install_programs`, which is the only code that
replaces `subprocess.run`, and only under Pyodide, where it starts nothing;
`manuscript_guard.web` holds all three. Every file comes from the
page's own origin, so that its Content-Security-Policy names no host but its own and the seven
registries `--lookup` asks, and a test holds that list to `lookup.run.Services` and
`auditing.registration.asked_at`.

The page is held to the command line, not trusted to match it: CI builds it as the Pages
workflow does and requires each report on the worked example to be the command line's word for
word, in Node and in Chrome and Firefox, with no request sent and every forbidden one refused.
Its limits are under Known gaps.

**What a reader sees** (the author, 2026-11-12, testing the live page: "not user friendly",
"a bit scary and not attractive at all", and a clock where he wanted to see what is being
done and how long is left). The page wears the landing page's colours and type, says in a
line what it does and that the paper stays on the computer, shows three steps, and offers an
invented example paper (`web/example-paper.md`) for a first visit. While a paper is checked
it lists the steps and the time left: the audit says each step as it starts
(`auditing.progress`: read, numbers, words, each lookup counted, report), the worker passes
each to the page and adds the PDF and the copy, and the page times the steps done against how
long each usually takes. The report is the PDF, shown in the page by the browser's own viewer
from a `blob:` address, the one kind of frame the policy allows (`frame-src blob:`); the text
report is shown only where the PDF could not be made, as the report there is then, and CI
still holds it to the command line's. Only a phone, whose
browser shows a PDF in a page of its own, opens it there. Where to find every place of every
finding is the PDF now, so the report names no box for it (`summary.DETAILS`).

The site's root is the project's landing page (`web/landing/`), and the audit page is in
`audit/` (Basile, 2026-11-06, the plan for a first visit). The landing page runs no script,
and its policy lets it load its own pictures, style and video and nothing else. Its one
`<script>` element is a block of data for search engines, of a type no browser runs, and the
test that holds the page allows that type alone. The data say what the page says, its status
with it, and give no rating or review, since there is none to give. Its pictures
are copied from `docs/img/` when the site is built, so a drawing has one home, and a picture it
names that is not there stops the build. Where it repeats the README (the commands, the numbers
of the status) a test holds it to the README, and its count of gates is read with the
README's. Its video (`media/video/`, rendered to `web/landing/media/`) plays muted and loops
with controls, and a rule of the style shows its still frame instead to a reader who asks for
less motion. Tests hold its captions file to the captions the composition burns in, the words
the page lists under it to that file, and its terminal to the lines of the README's demo.

The site's guides, under `guides/`, are seven pages of `docs/` (Basile, 2026-12-20: "The main
guides"), chosen for what an author, a co-author, an editor or a referee would search for. Each
is made from its file when the site is built and none is written for the site, so a guide and
its file never say two things, and there are no pages made only to be found. Its title and its
description for a search engine are the only words of its own (`GUIDES`). HTML in the file, but
for a drawing of `docs/img/` in the one form the build knows (`DRAWING`), stops the build, so
that a page of `docs/` cannot put a script or a style on the site; the page's
policy would refuse both. Since the site is built from a release, a guide is the one of the
version a reader installs, and it names that version.
