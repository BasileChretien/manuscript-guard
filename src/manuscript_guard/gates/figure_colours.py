"""G3 — a figure's colours stay apart for a reader with a colour-vision deficiency.

Two series told apart by colour alone can be one series to a reader with protanopia,
deuteranopia or tritanopia, and to anyone reading a page printed in grey. So each colour a
figure the manuscript places, by its binding or the ordinary way (`placed_figures.py`),
paints its marks in is read from the figure itself, its SVG or its PDF
(`gates/figure_svg.py`, `gates/figure_pdf.py`), and taken through what each deficiency
makes of it and through grey (`colour.py`: Machado et al. 2009, CIEDE2000):

* `figure-colours-confused`: two colours at least `colour.THRESHOLD` apart to normal vision
  are less than it apart to a reader with one of the deficiencies. A warning, never a
  failure; a note where the figure's `<name>.guard.yaml` gives a reason under
  `allow_colours` for each such pair (two series that differ by line style as well). The
  check reads colours only: a marker or a line style that also tells two series apart is
  not seen, and the guard file is where it is said.
* `figure-greyscale-confused`: the same, in grey. A note, and a warning where the journal's
  profile says its figures print in grey (`figures.print: greyscale`) or the guard asks for
  it (`greyscale: true`).
* `figure-colours-unread`: the figure has no SVG or PDF, so its colours were not read. A
  note: a raster's colours are blended at every edge, and are not guessed at.

* `figure-colours-scale`: the figure draws a continuous scale, three or more colours chained
  within the threshold of one another, greys apart, and running through 10 of lightness or
  more (`colour.scales`), and its colours are not compared,
  a note. Which colours are the scale's and which a series' is not known from the colours,
  and every rule for telling them apart was wrong one way or the other (the review of
  #398); its review looks at it. `figure-colours-many`, the same past `MANY` colours.

A text's colour is left out: text rarely tells one series from another, and black text
beside a dark mark is no confusion of data. So is a pair already close to normal vision,
which no deficiency made so, and a pair with white (`PAGE`), which is taken for the page.
"""

from __future__ import annotations

import re
from functools import cache
from itertools import combinations
from pathlib import Path

from manuscript_guard.colour import (
    DEFICIENCIES,
    GREYSCALE,
    SPAN,
    THRESHOLD,
    Confusion,
    confusions,
    hex_of,
    parse,
    scales,
)
from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import INFO, WARN, Finding, Report
from manuscript_guard.said import in_turn, say

GATE = "G3"
#: How many pairs a finding names before it counts the rest.
NAMED = 3
#: More distinct colours than this, and a figure's colours are not compared: finding a scale
#: among them, and comparing them, take time in their square.
MANY = 300
#: White, taken for the page a figure is drawn on: a pale colour beside it is a mark on the
#: page, not two marks a reader could confuse. On real papers 14 of the 25 pairs judged false
#: paired a colour with it (Basile, 2026-11-21). Exactly this colour: a near-white is still
#: paired. White still counts towards `MANY` (it never counted towards a scale, which takes
#: no grey).
PAGE = "#ffffff"
#: The palette a hint offers, where its own colours stay apart the way the finding is about
#: (`_offered`); where they do not, the hint names no palette and points to the table.
OFFERED = "okabe-ito"
#: What a hint that offers a palette says of a copy of it with other colours in.
_COPIES = {"okabe-ito": say("R's `palette.colors()` adds a grey that is not one of them")}
#: Each deficiency of `colour.DEFICIENCIES`, as a finding names it.
_WAYS = {"protanopia": say("protanopia"), "deuteranopia": say("deuteranopia"),
         "tritanopia": say("tritanopia")}  # fmt: skip
#: A colour as `allow_colours` may write one: a hex code, `rgb()`, `hsl()` or a name.
_WRITTEN = re.compile(r"#[0-9A-Fa-f]{3,8}\b|(?:rgb|hsl)a?\([^)]*\)|[A-Za-z]+", re.IGNORECASE)


def painted(path: Path) -> list[str] | None:
    """The colours a vector figure paints its marks in, text left out, as hex codes; None
    where it is no SVG or PDF that can be read."""
    from manuscript_guard.gates.figure_pdf import read_pdf
    from manuscript_guard.gates.figure_svg import read_svg

    suffix = path.suffix.lower()
    figure = read_svg(path) if suffix == ".svg" else read_pdf(path) if suffix == ".pdf" else None
    if figure is None:
        return None
    return list(dict.fromkeys(paint.colour for paint in figure.paints if not paint.text))


def check_figure_colours(project: Project) -> Report:
    """Each figure the manuscript places, for the colours it paints."""
    from manuscript_guard.gates.figure_alt import figures_placed
    from manuscript_guard.gates.figure_files import _files_of, _sidecar
    from manuscript_guard.gates.figures import _declared
    from manuscript_guard.gates.journal import figure_rules

    placed = figures_placed(project)
    if not placed:
        return Report()
    rules = figure_rules(project)
    findings: list[Finding] = []
    checked = 0
    for name, supplementary, sidecar, _bound in placed:
        # A figure's files are those beside its sidecar with its name, one per format: a
        # placed file's, the file and its exports in other formats beside it.
        stem = sidecar.name.removesuffix(".guard.yaml")
        # A picture in a format no journal's rules name, a `.webp`, is a raster all the
        # same, and is said to be unread rather than passed over.
        files = _files_of(sidecar.parent, stem) or _pictures(sidecar.parent, stem)
        # The SVG where there is one, as G3 reads the figure's text from it, else the PDF;
        # the PDF where the SVG cannot be read (round 1 of #398).
        vectors = [p for suffix in (".svg", ".pdf") for p in files if p.suffix.lower() == suffix]
        vector, colours = next(((p, c) for p in vectors if (c := painted(p)) is not None),
                               (vectors[0] if vectors else None, None))  # fmt: skip
        if colours is None:
            if files:
                findings.append(_unread(name, files[0], vector))
            continue
        checked += 1
        guard = _sidecar(sidecar)
        own = rules.get("supplementary") if supplementary else None
        held = {**rules, **own} if isinstance(own, dict) else rules
        grey = held.get("print") == "greyscale" or guard.get("greyscale") is True
        allowed = _allowed(_declared(sidecar, "allow_colours"))
        findings += _judged(name, vector, colours, grey, allowed, sidecar,
                            _shown(vector, project.root))  # fmt: skip
    return Report(tuple(findings)).with_counts(figures_colour_checked=checked)


def _shown(path: Path, root: Path | None) -> str:
    """A figure's file as its key names it: its path from the project's root with forward
    slashes, as written through any link, so that the key holds across machines and folders,
    or, where it is written outside and a link brings it back inside, its resolved path from
    the root. One outside the project as written and as resolved by its name alone, as the
    key did before: a path that climbs from the root to it would change with where the
    checkout sits where the manuscript names it by an absolute path, and would carry the
    author's folders (round 2 of #720), and by the time a figure reaches here its path is
    normalised, so how it was written is not known. Two figures of one name outside the
    project share a key (Known gaps). Its name too with no root given."""
    import os

    if root is None:
        return path.name
    for one, base in ((path, root), (path.resolve(), root.resolve())):
        try:
            said = Path(os.path.relpath(one, base)).as_posix()
        except ValueError:  # another drive
            continue
        if said != ".." and not said.startswith("../"):
            return said
    return path.name


def _pictures(folder: Path, stem: str) -> list[Path]:
    """The files beside a sidecar with its figure's name that G10 reviews (`REVIEWABLE`)."""
    import os

    from manuscript_guard.gates.figure_review import REVIEWABLE

    try:
        return sorted(path for path in folder.iterdir()
                      if os.path.normcase(path.stem) == os.path.normcase(stem)
                      and path.suffix.lower() in REVIEWABLE and path.is_file())  # fmt: skip
    except OSError:
        return []


def colour_findings(path: Path, name: str, *, greyscale: bool = False,
                    root: Path | None = None) -> list[Finding] | None:  # fmt: skip
    """What G3 says of the colours one vector file paints, outside the manuscript: the
    graphical abstract `communicate check` reads, which has no sidecar to allow a pair, its
    file named from the project's `root`. None where the file is no SVG or PDF that can be
    read."""
    colours = painted(path)
    if colours is None:
        return None
    return _judged(name, path, colours, greyscale, {}, None, _shown(path, root))


def _judged(
    name: str,
    vector: Path,
    colours: list[str],
    grey: bool,
    allowed: dict[frozenset[str], str],
    sidecar: Path | None,
    shown: str,
) -> list[Finding]:
    """The findings of one figure's colours: a scale or too many are not compared, and each
    way of seeing that confuses two of the rest is one finding, keyed by the figure's file as
    the project names it (`shown`) and the way."""
    if len(colours) > MANY:
        return [_many(name, vector, len(colours))]
    shades = scales([parse(code)[0] for code in colours])
    if shades:
        return [_scale(name, vector, len(shades))]
    findings = []
    found = confusions([parse(code)[0] for code in colours if code != PAGE])
    for way in (*DEFICIENCIES, GREYSCALE):
        pairs = [c for c in found if c.seen == way]
        if not pairs:
            continue
        open_ = [c for c in pairs if _reason(c, allowed) is None]
        severity = WARN if open_ and (way != GREYSCALE or grey) else INFO
        findings.append(_confused(vector, way, open_ or pairs, allowed, severity, sidecar,
                                  shown))  # fmt: skip
    return findings


def _allowed(declared: list[tuple[str, str]]) -> dict[frozenset[str], str]:
    """Each declared exemption, a colour or the pairs of the colours it names, with its
    reason. A colour may be written as a hex code, `rgb()`, `hsl()` or a name; a word that
    is none is passed over."""
    out = {}
    for value, why in declared:
        codes = sorted({hex_of(found[0]) for word in _WRITTEN.findall(value)
                        if (found := parse(word)) is not None})  # fmt: skip
        if len(codes) == 1:
            out[frozenset(codes)] = why
        for pair in combinations(codes, 2):
            out[frozenset(pair)] = why
    return out


def _reason(pair: Confusion, allowed: dict[frozenset[str], str]) -> str | None:
    """The reason the guard gives for this pair, or for either colour of it."""
    for key in (frozenset((pair.first, pair.second)), frozenset((pair.first,)),
                frozenset((pair.second,))):  # fmt: skip
        if key in allowed:
            return allowed[key]
    return None


def _confused(
    path: Path,
    way: str,
    pairs: list[Confusion],
    allowed: dict[frozenset[str], str],
    severity: str,
    sidecar: Path | None,
    shown: str,
) -> Finding:
    """One way of seeing's finding on a figure's colours, which names the pairs it confuses.
    Its key names the figure's file and the way, `figures/forest.svg@deuteranopia`, never the
    pairs, which another rule for comparing them changes (`keys`, Basile, 2026-11-21): one
    figure is one sidecar and one file, so no two findings of one way share it."""
    worst = sorted(pairs, key=lambda c: c.after)
    named = in_turn([
        say(
            "{first} and {second}, {normal} apart to normal vision, {after}",
            first=c.first,
            second=c.second,
            normal=format(c.normal, ".0f"),
            after=format(c.after, ".1f"),
        )
        for c in worst[:NAMED]
    ])  # fmt: skip
    who = (say("printed in grey") if way == GREYSCALE
           else say("to a reader with {way}", way=_WAYS[way]))  # fmt: skip
    reasons = sorted({r for c in pairs if (r := _reason(c, allowed)) is not None})
    if severity == INFO and reasons:
        hint = say("the figure's guard file gives the reason: {reasons}", reasons=in_turn(reasons))
    else:
        hint = _advice(way, sidecar)
    message = say(
        "{file}: colours that are one colour {who} (CIEDE2000; {threshold} is the least "
        "taken to tell two apart): {named}",
        file=path.name,
        who=who,
        threshold=format(THRESHOLD, "g"),
        named=named,
    )
    if len(pairs) > NAMED:
        message = say("{said}; and {count} more pairs", said=message, count=len(pairs) - NAMED)
    return Finding(
        gate=GATE,
        code="figure-greyscale-confused" if way == GREYSCALE else "figure-colours-confused",
        severity=severity,
        message=message,
        path=path,
        hint=hint,
        subject=f"{shown}@{way}",
    )


def _advice(way: str, sidecar: Path | None) -> str:
    """What to do about colours one `way` of seeing makes one. A palette is offered only
    where its own colours stay apart that way: Okabe and Ito's were offered for grey, where
    their orange and sky blue are one. And the check sees no marker or line style, so a
    figure whose series differ by one as well says so in its guard file."""
    where = say("in grey") if way == GREYSCALE else say("for a reader with {way}", way=_WAYS[way])
    offered = _offered(way)
    if offered is None:
        palette = (say(
            "take colours that stay apart {where}: `manuscript-guard palettes` says "
            "how many of each palette's colours do",
            where=where,
        ))  # fmt: skip
    else:
        from manuscript_guard.palettes import palette as named

        palette = say(
            "take colours that stay apart {where}, as the {count} colours of `{offered}` do",
            where=where,
            count=len(named(offered).colours),
            offered=offered,
        )  # fmt: skip
        if offered in _COPIES:
            palette = say("{said} ({copies})", said=palette, copies=_COPIES[offered])
    hint = (
        say(
            "tell the series apart by something besides colour as well (a marker, a line style, "
            "a label on the line), or {palette}. The check reads colours only and cannot see a "
            "marker or a line style",
            palette=palette,
        )
    )
    if sidecar is None:
        return hint
    return (say(
        "{hint}: where the series already differ by one, give that as the reason in "
        "{name} under allow_colours, with the pair",
        hint=hint,
        name=sidecar.name,
    ))  # fmt: skip


@cache
def _offered(way: str) -> str | None:
    """`OFFERED`, where no two of its colours are one colour as `way` makes them; else None."""
    from manuscript_guard.palettes import palette

    own = [parse(code)[0] for code in palette(OFFERED).colours]
    return None if confusions(own, (way,)) else OFFERED


_SCALE_HINT = (
    "look at it under `readable-and-accessible` in its review: whether its series stay apart "
    "for a reader with a colour-vision deficiency, and whether the scale's lightness runs one "
    "way, as viridis, cividis and Crameri's maps are drawn to; or draw the scale and the "
    "series as figures of their own, and the series' colours are compared"
)


def _many(name: str, path: Path, count: int) -> Finding:
    return Finding(
        gate=GATE,
        code="figure-colours-many",
        severity=INFO,
        message=say(
            "figure {name} paints {count} colours: they were not compared for readers "
            "with a colour-vision deficiency",
            name=repr(name),
            count=count,
        ),
        path=path,
        hint="look at it under `readable-and-accessible` in its review: so many colours are a "
        "scale or more categories than colour alone can tell apart; draw a panel of series "
        "as a figure of its own, and its colours are compared",
    )


def _scale(name: str, path: Path, count: int) -> Finding:
    return Finding(
        gate=GATE,
        code="figure-colours-scale",
        severity=INFO,
        message=say(
            "figure {name} draws a continuous scale ({count} shades, each within "
            "{threshold} of another and running through {span} of lightness): its colours "
            "were not compared for readers with a colour-vision deficiency, since which are the "
            "scale's and which a series' is not known from the colours",
            name=repr(name),
            count=count,
            threshold=format(THRESHOLD, "g"),
            span=format(SPAN, "g"),
        ),
        path=path,
        hint=_SCALE_HINT,
    )


def _unread(name: str, path: Path, vector: Path | None) -> Finding:
    why = (
        say("{name} could not be read", name=vector.name)
        if vector is not None
        else say("it has no SVG or PDF, and a raster's colours are blended at every edge")
    )
    return Finding(
        gate=GATE,
        code="figure-colours-unread",
        severity=INFO,
        message=say(
            "the colours of figure {name} were not checked for readers with a "
            "colour-vision deficiency: {why}",
            name=repr(name),
            why=why,
        ),
        path=path,
        hint="save it as SVG or PDF beside the raster, from the same script, and the colours "
        "it paints are read from that",
    )
