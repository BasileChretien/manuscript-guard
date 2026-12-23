"""The audit's report as a PDF: what the page draws, on pages a reader can keep and pass on
(the author's audit, 2026-11-10: "The best would be an interactive pdf"; 2026-11-11: "Make
the pdf interactive and visually appealing ... professional, modern", with a line at the
bottom saying it was made with manuscript-guard, and one saying how few of its checks an
audit runs, with a link to using it fully).

It is drawn from the report's view (`auditing.report.view`, with every place and every
section, as `--details` gives them), so that the PDF, the page and the text say the same:

* a cover band with the title, and the report's first lines;
* "What was checked": a tile for each check in the colour of where it stands
  (`summary.standings`: nothing found, to look at, counted as an error, not run, or the
  questions to the author open, "2 QUESTIONS"), what it
  found, and a link to its section;
* what was not read, and how the headings were read;
* the findings on the words by kind, each kind with its count, its hint once in a box, and
  every place, its message, its quote under a rule and its own hint;
* each other section as its text, under a heading that links back to the summary;
* what an audit leaves to a paper written with manuscript-guard, with a link to how.

Every heading is a bookmark, a kind's under its paper's; every page has the report's title
at its top, from the second, and at its foot "Made with manuscript-guard", a link to the
project, and the page's number of all. `pdfwriter` sets it, in the standard fonts.
"""

from __future__ import annotations

import datetime
import re
from pathlib import Path

from manuscript_guard.auditing.summary import ASKED, CLEAR, COUNTED, LOOK, NOT_RUN
from manuscript_guard.findings import lines_withheld
from manuscript_guard.pdfwriter import HEIGHT, MARGIN, WIDTH, Margins, Pdf, fitted, rgb

#: How far a line of a section's text is set in for each space it opens with.
INDENT = 4.5
#: A check's name in the table, linked to the section whose heading opens with its first
#: word: "Numbers in the outputs" to "Numbers in the outputs", "Writing and language" to
#: the findings on the words.
_FIRST_WORD = re.compile(r"\w+")
#: Where a reader learns to use the tool fully: its front page, which links the rest.
HOME = "https://basilechretien.github.io/manuscript-guard/"
SHOWN_HOME = "basilechretien.github.io/manuscript-guard"

INK = rgb("#1b2433")
MUTED = rgb("#556070")
FAINT = rgb("#8a93a3")
LINE = rgb("#d9dee7")
PANEL = rgb("#f3f5f9")
ACCENT = rgb("#1f5f8b")
DEEP = rgb("#15324f")
SOFT = rgb("#c9dcec")
CALL = rgb("#eaf2f9")
WHITE = (1.0, 1.0, 1.0)
#: Each standing's colour and the words its tile says it in.
STANDING = {
    CLEAR: (rgb("#2e7d4f"), "NOTHING FOUND"),
    LOOK: (rgb("#a8650a"), "TO LOOK AT"),
    COUNTED: (rgb("#b3261e"), "COUNTED AS AN ERROR"),
    NOT_RUN: (rgb("#7a8294"), "NOT RUN"),
    # Said with their number, "2 QUESTIONS" (`asked_words`; Basile, 2026-11-17).
    ASKED: (rgb("#1f5f8b"), "QUESTIONS"),
}


def asked_words(count: int) -> str:
    """What the tile of a check that asks the author `count` questions says."""
    return f"{count} QUESTION" + ("" if count == 1 else "S")
COLUMN = WIDTH - 2 * MARGIN
#: The months in English, whatever the machine's language: the report is in English.
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December")  # fmt: skip


def _key(heading: str) -> str:
    found = _FIRST_WORD.search(heading)
    return f"section:{found.group(0).lower() if found else heading}"


def written(view: dict, title: str, version: str, *, ran: tuple[str, ...] = (),
            on: datetime.date | None = None) -> bytes:  # fmt: skip
    """The PDF of the report whose view is `view`, titled `title`; `ran` names the gates the
    audit ran, which the closing says are few of the tool's; `on` is the day it is dated."""
    day = on or datetime.date.today()
    # Drawn twice: the contents give each part's page, which only a drawing says. The page
    # numbers stand in a column of their own width, so the second drawing is laid out as
    # the first (the author, 2026-11-12: "make the pdf really interactive").
    first = _drawn(view, title, version, ran, day, {})
    pages = {key: page + 1 for key, (page, _top) in first.places.items()}
    return _drawn(view, title, version, ran, day, pages).bytes()


def _drawn(view: dict, title: str, version: str, ran: tuple[str, ...], on: datetime.date,
           pages: dict[str, int]) -> Pdf:  # fmt: skip
    """The report drawn, the contents giving each part's page from `pages`, by its key."""
    from manuscript_guard.gates import GATES

    pdf = Pdf(title=title, producer=f"manuscript-guard {version}", author="manuscript-guard",
              subject="What manuscript-guard's audit found in a paper",
              frame=Margins(running=title, foot=f"Made with manuscript-guard {version}  ·  "
                            f"{SHOWN_HOME}", uri=HOME, color=FAINT, rule=LINE,
                            home="checks"))  # fmt: skip
    _cover(pdf, view, title, version, on)
    _glance(pdf, view)
    _contents(pdf, view, pages)
    for at, (heading, said) in enumerate(view["notes"]):
        _note(pdf, heading, said, _note_key(at))
    _words(pdf, view)
    _words_asked_go_to_the_questions(pdf, view)
    for heading, text in view["sections"]:
        _section(pdf, heading, text)
    _closing(pdf, view, len(GATES), ran)
    return pdf


def _kind_key(paper: int, kind: int) -> str:
    return f"kind:{paper}:{kind}"


def _paper_key(paper: int) -> str:
    """Each paper's words under a key of its own: two papers' headings under one key took
    the first's place for both (round 1 of #646)."""
    return f"section:writing:{paper}"


def _note_key(note: int) -> str:
    return f"note:{note}"


def _parts(view: dict) -> list[tuple[str, str, int | None, int]]:
    """What the contents list, in the order the report has it: each note (what was not read,
    how the headings were read), each paper's words with each kind of finding under them, the
    paper's name given where several papers were audited, and each other section; each with
    its key, its count where it has one, and how far it is set in (round 1 of #646)."""
    several = len(view["words"]) > 1
    parts: list[tuple[str, str, int | None, int]] = [
        (heading.rstrip(":"), _note_key(at), None, 0)
        for at, (heading, _said) in enumerate(view["notes"])]  # fmt: skip
    for at, paper in enumerate(view["words"]):
        if not paper["note"] and not paper["kinds"]:
            continue
        heading = f"Writing and language: {paper['paper']}" if several else "Writing and language"
        parts.append((heading, _paper_key(at), None, 0))
        parts += [(kind["title"], _kind_key(at, place), kind["count"], 1)
                  for place, kind in enumerate(paper["kinds"])]  # fmt: skip
    parts += [(heading, _key(heading), None, 0) for heading, _text in view["sections"]]
    return parts


def _contents(pdf: Pdf, view: dict, pages: dict[str, int]) -> None:
    """In this report: each part `_parts` gives (each note, each paper's words and each kind
    of finding under them, each other section), a line that links to it, with its count and
    its page; what a reader of a long report goes to first."""
    _contents_of(pdf, _parts(view), pages)


def _contents_of(pdf: Pdf, parts: list[tuple[str, str, int | None, int]],
                 pages: dict[str, int]) -> None:  # fmt: skip
    """In this report: each of `parts`, its title, its key, its count or None and how far it
    is set in, a line that links to it, with its count and its page (`_contents`; the
    editor's report, `editor_pdf`)."""
    if not parts:
        return
    _heading(pdf, "In this report", key="contents", level=2, back=False)
    column = 34.0
    for title, key, count, depth in parts:
        size, kind = (9.3, "regular") if depth else (9.8, "bold")
        indent = 14.0 * depth
        lines = pdf.wrap(title, kind, size, COLUMN - indent - column - 40)
        step = size * 1.4
        top = pdf.ensure(step * len(lines) + 2)
        for at, line in enumerate(lines):
            pdf.put(line, x=MARGIN + indent, top=top - step * at, kind=kind, size=size,
                    color=INK, link=key)  # fmt: skip
        last = top - step * (len(lines) - 1)
        if count is not None:
            wide = pdf.measure(lines[-1], kind, size)
            said = str(count)
            pill = pdf.measure(said, "bold", 7.5) + 10
            pdf.rect(MARGIN + indent + wide + 7, last + 0.5, pill, 11.5, SOFT, 5.75)
            pdf.put(said, x=MARGIN + indent + wide + 12, top=last - 1.5, kind="bold", size=7.5,
                    color=DEEP)  # fmt: skip
        page = str(pages.get(key, ""))
        pdf.put(page, x=WIDTH - MARGIN - pdf.measure(page, "regular", size), top=last, size=size,
                color=ACCENT, link=key)  # fmt: skip
        pdf.link_area(MARGIN + indent, top + 1, COLUMN - indent, step * len(lines), key)
        pdf.y = top - step * len(lines)
    pdf.gap(6)


# ---------------------------------------------------------------------------- the parts


def _cover(pdf: Pdf, view: dict, title: str, version: str, on: datetime.date) -> None:
    """The band at the top of the first page: what it is, the title, the day and the
    version; then the report's first lines."""
    pdf.ensure(0)
    # A title naming many papers is set smaller, in four lines at most, the last cut.
    size = 21.0
    lines = pdf.wrap(title, "bold", size, COLUMN)
    if len(lines) > 2:
        size = 15.0
        lines = pdf.wrap(title, "bold", size, COLUMN)
    if len(lines) > 4:
        lines = [*lines[:3], fitted(lines[3] + " " + " ".join(lines[4:]), "F2", size, COLUMN)]
    step = size * 1.24
    band = 74 + step * len(lines)
    # Past the page's edges, so that no reader leaves a hairline of paper beside it.
    pdf.rect(-2, HEIGHT + 2, WIDTH + 4, band + 2, DEEP)
    pdf.rect(-2, HEIGHT - band, WIDTH + 4, 3.5, ACCENT)
    pdf.put("MANUSCRIPT-GUARD   ·   AUDIT REPORT", x=MARGIN, top=HEIGHT - 30, kind="bold",
            size=8, color=SOFT)  # fmt: skip
    pdf.y = HEIGHT - 44
    pdf.bookmark(title, 1, key="top")
    for at, line in enumerate(lines):
        pdf.put(line, x=MARGIN, top=HEIGHT - 44 - step * at, kind="bold", size=size,
                color=WHITE)  # fmt: skip
    dated = f"{on.day} {MONTHS[on.month - 1]} {on.year}  ·  manuscript-guard {version}"
    pdf.put(dated, x=MARGIN, top=HEIGHT - band + 26, size=9, color=SOFT)
    pdf.y = HEIGHT - band - 22
    for line in view["header"]:
        _flow(pdf, line, size=10.5, color=INK)
    pdf.gap(10)


def _heading(pdf: Pdf, text: str, *, key: str | None = None, level: int = 1,
             back: bool = True) -> None:  # fmt: skip
    """A section's heading: an accent bar beside it, its bookmark, the place `key`, and a
    link back to the summary at its right."""
    size = 15.0 if level == 1 else 12.5
    lines = pdf.wrap(text, "bold", size, COLUMN - 14 - (110 if back else 0))
    pdf.gap(size * 0.9)
    top = pdf.ensure(size * 1.3 * len(lines) + 70)
    pdf.bookmark(text, level, key)
    pdf.rect(MARGIN, top + 1, 3.5, size * 1.25 * len(lines), ACCENT, 1.5)
    for at, line in enumerate(lines):
        pdf.put(line, x=MARGIN + 12, top=top - size * 1.25 * at, kind="bold", size=size,
                color=INK)  # fmt: skip
    if back:
        said = "Back to the summary"
        pdf.put(said, x=WIDTH - MARGIN - pdf.measure(said, "regular", 8), top=top - 4, size=8,
                color=ACCENT, link="checks")  # fmt: skip
    pdf.y = top - size * 1.25 * len(lines) - 8


def _flow(pdf: Pdf, text: str, *, size: float = 9.5, kind: str = "regular",
          color=INK, indent: float = 0.0, link: str | None = None) -> None:  # fmt: skip
    """Text flowing down the column from `indent`, a page broken where it must."""
    step = size * 1.35
    for line in pdf.wrap(text, kind, size, COLUMN - indent):
        top = pdf.ensure(step)
        pdf.put(line, x=MARGIN + indent, top=top, kind=kind, size=size, color=color, link=link)
        pdf.y = top - step


def _glance(pdf: Pdf, view: dict) -> None:
    """A tile for each check, two to a row, in the colour of where it stands, each a link to
    its section."""
    _heading(pdf, "What was checked", key="checks", level=2, back=False)
    standing = view.get("standing") or {}
    gap = 12.0
    wide = (COLUMN - gap) / 2
    checks = view["checks"]
    for at in range(0, len(checks), 2):
        pair = checks[at:at + 2]
        drawn = [(name, said, pdf.wrap(name, "bold", 10.5, wide - 26),
                  pdf.wrap(said, "regular", 8.8, wide - 26)) for name, said in pair]
        high = max(30 + 13 * len(names) + 11.5 * len(saids) for _n, _s, names, saids in drawn)
        top = pdf.ensure(high + gap)
        for column, (name, _said, names, saids) in enumerate(drawn):
            x = MARGIN + column * (wide + gap)
            state = standing.get(name, LOOK)
            color, words = STANDING[state]
            if state == ASKED:
                words = asked_words((view.get("asked") or {}).get(name, 0))
            pdf.rect(x, top, wide, high, PANEL, 6)
            pdf.rect(x + 7, top - 8, 3.5, high - 16, color, 1.75)
            pdf.put(words, x=x + 18, top=top - 9, kind="bold", size=7, color=color)
            for line_at, line in enumerate(names):
                pdf.put(line, x=x + 18, top=top - 21 - 13 * line_at, kind="bold", size=10.5,
                        color=INK)  # fmt: skip
            below = top - 23 - 13 * len(names)
            for line_at, line in enumerate(saids):
                pdf.put(line, x=x + 18, top=below - 11.5 * line_at, size=8.8, color=MUTED)
            pdf.link_area(x, top, wide, high, _key(name))
        pdf.y = top - high - gap
    pdf.gap(4)


def _note(pdf: Pdf, heading: str, said: list[str], key: str | None = None) -> None:
    """What was not read, or how the headings were read: a heading of the summary's level
    and each item in a panel; the place `key`, which the contents link to."""
    pdf.gap(4)
    top = pdf.ensure(40)
    pdf.bookmark(heading.rstrip(":"), 2, key)
    pdf.put(heading.rstrip(":"), x=MARGIN, top=top, kind="bold", size=10.5, color=INK)
    pdf.y = top - 16
    for item in said:
        _boxed(pdf, item, color=MUTED, size=8.8)


def _boxed(pdf: Pdf, text: str, *, label: str = "", color=MUTED, size: float = 8.8,
           fill=PANEL, indent: float = 0.0) -> None:  # fmt: skip
    """`text` in a rounded panel, under `label` where there is one; flowing on, panel by
    panel, where it does not fit on one page."""
    lines = pdf.wrap(text, "regular", size, COLUMN - indent - 24)
    step = size * 1.35
    head = 12.0 if label else 0.0
    while lines:
        room = max(1, int((pdf.ensure(step + head + 16) - MARGIN - head - 14) // step))
        part, lines = lines[:room], lines[room:]
        high = head + step * len(part) + 14
        top = pdf.ensure(high)
        pdf.rect(MARGIN + indent, top, COLUMN - indent, high, fill, 5)
        if label:
            pdf.put(label, x=MARGIN + indent + 12, top=top - 8, kind="bold", size=7.5,
                    color=ACCENT)  # fmt: skip
        for at, line in enumerate(part):
            pdf.put(line, x=MARGIN + indent + 12, top=top - 8 - head - step * at, size=size,
                    color=color)  # fmt: skip
        pdf.y = top - high - 6
        label, head = "", 0.0


def _words(pdf: Pdf, view: dict) -> None:
    """The findings on the words, kind by kind; the paper's name over them wherever several
    papers were audited, though only one has findings (round 1 of #631), since no place
    under it names the paper again."""
    several = len(view["words"]) > 1
    for at, paper in enumerate(view["words"]):
        if not paper["note"] and not paper["kinds"]:
            continue
        heading = f"Writing and language: {paper['paper']}" if several else "Writing and language"
        _heading(pdf, heading, key=_paper_key(at))
        # The summary's tile goes to the first paper's words.
        pdf.places.setdefault(_key("Writing"), pdf.places[_paper_key(at)])
        if paper["note"]:
            _flow(pdf, paper["note"])
            continue
        _flow(pdf, "For a reader to look at, kind by kind: none of these is counted as an error.",
              size=9, color=MUTED)  # fmt: skip
        for place, kind in enumerate(paper["kinds"]):
            _kind(pdf, kind, _kind_key(at, place))


def _words_asked_go_to_the_questions(pdf: Pdf, view: dict) -> None:
    """The words' tile, where it stands `ASKED` and no paper's words are drawn, G14's
    question being all they have, goes to the questions to the author, where that question
    stands: else the tile linked nowhere (round 2 of #701)."""
    if _key("Writing") in pdf.places:
        return
    if (view.get("standing") or {}).get("Writing and language") != ASKED:
        return
    for at, (heading, _said) in enumerate(view["notes"]):
        if heading.startswith("Questions for the author") and _note_key(at) in pdf.places:
            pdf.places[_key("Writing")] = pdf.places[_note_key(at)]
            return


def _kind(pdf: Pdf, kind: dict, key: str | None = None) -> None:
    """One kind of finding on the words: its title and count, a line under it where it has a
    `note` (the editor's report's record on published papers, `editor_pdf`), its hint once
    where its places share one, and each place, its message, its quote and its own hint; the
    place `key`, which the contents link to, and a link back to them. The check's code (G14)
    is left to the text: it names nothing a reader of the PDF can look up there."""
    title = kind["title"]
    # Room at its right for its count and the link back, which stand on its first line.
    lines = pdf.wrap(title, "bold", 11.5, COLUMN - 115)
    pdf.gap(10)
    top = pdf.ensure(14 * len(lines) + 60)
    pdf.bookmark(f"{title} ({kind['count']})", 2, key)
    for at, line in enumerate(lines):
        pdf.put(line, x=MARGIN, top=top - 14 * at, kind="bold", size=11.5, color=INK)
    said = "Back to the contents"
    pdf.put(said, x=WIDTH - MARGIN - pdf.measure(said, "regular", 7.5), top=top - 3, size=7.5,
            color=ACCENT, link="contents")  # fmt: skip
    count = str(kind["count"])
    wide = pdf.measure(lines[-1], "bold", 11.5)
    pill = pdf.measure(count, "bold", 8) + 12
    last = top - 14 * (len(lines) - 1)
    pdf.rect(MARGIN + wide + 8, last + 1, pill, 13, SOFT, 6.5)
    pdf.put(count, x=MARGIN + wide + 14, top=last - 2, kind="bold", size=8, color=DEEP)
    pdf.y = top - 14 * len(lines) - 6
    if kind.get("note"):
        _flow(pdf, kind["note"], size=8.6, color=MUTED)
    if kind.get("hint"):
        _boxed(pdf, kind["hint"], label="WHAT TO DO", color=INK, size=8.8)
    for place in kind["places"]:
        _place(pdf, place)


def _place(pdf: Pdf, place: dict) -> None:
    """One place of a finding: where it is, what it says, its quote under a rule, and its
    own hint."""
    pdf.gap(4)
    pdf.ensure(40)
    # Wrapped, as a place may be long: a file of a LaTeX tree by its path (round 1 of #635).
    _flow(pdf, place["where"], size=8.3, kind="bold", color=ACCENT, indent=6)
    _flow(pdf, place["message"], size=9.3, indent=6)
    if place.get("context"):
        step = 8.3 * 1.35
        for line in pdf.wrap(place["context"], "oblique", 8.3, COLUMN - 26):
            line_top = pdf.ensure(step)
            pdf.rule(MARGIN + 12, line_top + 1, MARGIN + 12, line_top - step + 1, LINE, 1.6)
            pdf.put(line, x=MARGIN + 20, top=line_top, kind="oblique", size=8.3, color=FAINT)
            pdf.y = line_top - step
    if place.get("hint"):
        _flow(pdf, f"What to do: {place['hint']}", size=8.3, color=MUTED, indent=20)


def _section(pdf: Pdf, heading: str, text: str) -> None:
    """Another section, as its text: its lines set in by their spaces, those in capitals,
    the text's own subheadings, in bold."""
    _heading(pdf, heading, key=_key(heading))
    for line in text.split("\n"):
        stripped = line.lstrip(" ")
        if not stripped:
            pdf.gap(4)
            continue
        loud = stripped[:12].isupper() and stripped.endswith(":")
        _flow(pdf, stripped, size=9, kind="bold" if loud else "regular",
              color=INK if loud else MUTED if stripped.startswith(("Hint", "What")) else INK,
              indent=INDENT * (len(line) - len(stripped)))  # fmt: skip


def _named(gates: tuple[str, ...]) -> str:
    """"G2, G6 and G14"."""
    return gates[0] if len(gates) == 1 else ", ".join(gates[:-1]) + " and " + gates[-1]


def _closing(pdf: Pdf, view: dict, gates: int, ran: tuple[str, ...]) -> None:
    """The report's last line, then what an audit leaves to a paper written with the tool,
    with the link to how (the author, 2026-11-11: "only a few gates were checked, see this
    link to see how use fully this programme"). The gates named are those the audit ran,
    `--journal`'s G4 among them where it was given (round 1 of #635)."""
    if view.get("closing"):
        pdf.gap(10)
        _flow(pdf, view["closing"], size=9.5, color=MUTED)
    pdf.gap(14)
    through = (f", through {len(ran)} of manuscript-guard's {gates} gates ({_named(ran)}), in "
               "part" if ran else f", through a few of manuscript-guard's {gates} gates, in part")
    body = pdf.wrap(
        "An audit reads a paper that is already written: its numbers, against each other and "
        f"against the outputs given, and its words and its reference list{through}. Written "
        f"with manuscript-guard, a paper is held to all {gates} as it is written: every "
        "number traced to the analysis that produced it, every quote found in its source, "
        "the figures reviewed, the analysis plan and the journal's rules kept, and the "
        "reporting checklist addressed.",
        "regular", 9.3, COLUMN - 36)  # fmt: skip
    step = 9.3 * 1.4
    high = 34 + step * len(body) + 30
    top = pdf.ensure(high)
    pdf.rect(MARGIN, top, COLUMN, high, CALL, 8)
    pdf.rect(MARGIN, top, 4, high, ACCENT, 2)
    pdf.bookmark("What an audit does not check", 1)
    pdf.put("This audit ran only a few of manuscript-guard's checks", x=MARGIN + 18,
            top=top - 14, kind="bold", size=11.5, color=DEEP)  # fmt: skip
    for at, line in enumerate(body):
        pdf.put(line, x=MARGIN + 18, top=top - 34 - step * at, size=9.3, color=INK)
    said = "See how to use it fully:"
    below = top - 34 - step * len(body) - 6
    wide = pdf.put(said, x=MARGIN + 18, top=below, kind="bold", size=9.3, color=DEEP)
    pdf.put(SHOWN_HOME, x=MARGIN + 18 + wide + 5, top=below, kind="bold", size=9.3,
            color=ACCENT, uri=HOME)  # fmt: skip
    pdf.y = top - high - 10


def report_pdf(report, discrimination, root: Path | None, paper_names: list[str], *,
               page: bool = False) -> bytes:  # fmt: skip
    """The PDF of the audit `report`: its view with every place and every section, made for
    the web page's reader with `page`, else for the command line's (`report.view`)."""
    from manuscript_guard import __version__
    from manuscript_guard.auditing.report import view

    drawn = view(report, discrimination, root, details=True, page=page)
    names = ", ".join(paper_names) or "the paper"
    return written(drawn, lines_withheld(f"Audit of {names}"), __version__,
                   ran=gates_run(report))  # fmt: skip


def gates_run(report) -> tuple[str, ...]:
    """The gates the audit ran: G2's rule on the counts held back, always; G6 and G14 on the
    words, G7 on the reference list and G4 under --journal, each where it read something and
    not where it left only a note of why not (round 2 of #635)."""
    words = any(run.writing or run.language or not run.note for run in report.gates or [])
    listed = any(not census.note for census in report.references or [])
    journal = report.journal is not None and not report.journal.note
    ran = ["G2"] + (["G4"] if journal else []) + (["G6"] if words else []) + (
        ["G7"] if listed else []) + (["G14"] if words else [])
    return tuple(ran)
