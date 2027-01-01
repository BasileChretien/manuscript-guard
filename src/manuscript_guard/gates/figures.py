"""G3 — numbers drawn inside a figure are traceable too.

A figure is the easiest place for a stale number to survive. It is rendered once, looked at
rather than read, and no prose check ever touches it.

Two checks, because neither alone is enough:

1. **The script reads the results.** A figure script that never opens the results file is
   drawing from somewhere else, and nothing downstream can tell where.
2. **The rendered text is accounted for.** Every numeric atom in the figure's own text
   layer must match a results display string, or classify as a convention, label or term
   exactly as prose does.

Check 2 needs a text layer, so it works on SVG and on PDF when `pdftotext` is available.
Raster output cannot be inspected at all, and that is reported rather than passed over:
a figure this gate cannot read is a figure nobody has checked.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

from manuscript_guard.classify import UNCLASSIFIED, Classifier
from manuscript_guard.contracts.project import Project
from manuscript_guard.contracts.results import Results
from manuscript_guard.findings import FAIL, WARN, Finding, Report, cut
from manuscript_guard.gates.figure_source import check_figure_source
from manuscript_guard.paths import FIGURE_SCRIPT_SUFFIXES
from manuscript_guard.render import same_render
from manuscript_guard.said import in_turn, say
from manuscript_guard.text.east_asian import folded
from manuscript_guard.text.tokens import find_atoms, written

GATE = "G3"

SCRIPT_SUFFIXES = FIGURE_SCRIPT_SUFFIXES
TEXT_FORMATS = {".svg", ".pdf"}
OPAQUE_FORMATS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".gif", ".webp", ".eps"}

# Naming the toolkit is not the same as reading the results from it. This matched a bare
# `manuscript_guard` anywhere, so `from manuscript_guard.render import record` — which the
# example figure script now needs in order to prove its own outputs — counted as reading
# results, and a script that hardcoded every number passed. Matched on the reading API.
_USES_API = re.compile(
    r"\b(?:load_results|read_results|mg_read_results)\b|manuscript_?guard[.:]+results",
    re.IGNORECASE,
)
_NAMES_RESULTS = re.compile(r"""['"`]results['"`]|\bresults[/\\]""")
_READS_JSON = re.compile(r"\.json\b|from_?JSON|read_json|jsonlite", re.IGNORECASE)


def _reads_results(text: str) -> bool:
    """Whether a figure script appears to obtain its values from the results file.

    A heuristic, and treated as one. Path joining means the results file rarely appears as
    a single literal, so this looks for the directory name and a JSON read separately.
    """
    if _USES_API.search(text):
        return True
    return bool(_NAMES_RESULTS.search(text) and _READS_JSON.search(text))


def check_figures(project: Project, results: Results) -> Report:
    figures_dir = project.path("figures")
    if not figures_dir.exists():
        return Report(counts={"figure_scripts": 0, "figures_checked": 0})

    classifier = Classifier.load(project.extra_conventions, project.extra_terms)
    allowed = _allowed(v.display for v in results.values.values())

    report = Report()
    scripts: list[Path] = []
    numeric_output: set[str] = set()
    # Figures whose text could not be read at all. A script behind one of these must not
    # have its results check softened on the grounds that "it draws no numbers": nobody
    # knows whether it draws numbers.
    unreadable: set[str] = set()
    inspected = 0
    opaque = 0

    for path in sorted(figures_dir.rglob("*")):
        if not path.is_file():
            continue
        suffix = path.suffix.lower()

        if suffix in SCRIPT_SUFFIXES:
            scripts.append(path)
            continue

        if suffix in OPAQUE_FORMATS:
            # Skipped only when a manifest says this raster and its vector sibling came out
            # of the same run, and both still match the digests it recorded. The pairing
            # used to be assumed from the filename alone: render both honestly, then
            # re-render only the PNG from a script elsewhere, and the retouched PNG went
            # into the .docx while G3 read the correct SVG.
            siblings = [
                path.with_suffix(vector)
                for vector in TEXT_FORMATS
                if path.with_suffix(vector).exists()
            ]
            if siblings:
                if any(same_render(path, sibling) for sibling in siblings):
                    continue
                report = report.with_findings(
                    Finding(
                        gate=GATE,
                        code="figure-render-unproven",
                        severity=WARN,
                        message=say(
                            "{file} is not checked because {name} exists, "
                            "but nothing shows the two were rendered together",
                            file=path.name,
                            name=siblings[0].name,
                        ),
                        path=path,
                        hint=_record_hint(path, siblings[0], project.root),
                    )
                )
                continue
            opaque += 1
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="figure-not-inspectable",
                    severity=WARN,
                    message=say(
                        "{file} has no text layer, so its numbers cannot be checked",
                        file=path.name,
                    ),
                    path=path,
                    hint="export SVG or PDF alongside it if the figure carries numeric annotations",
                )
            )
            continue

        if suffix not in TEXT_FORMATS:
            continue

        text = _extract_text(path)
        if text is None:
            unreadable.add(path.stem)
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="figure-unreadable",
                    severity=WARN,
                    message=say("could not read a text layer from {file}", file=path.name),
                    path=path,
                    hint="install poppler's pdftotext to inspect PDF figures",
                )
            )
            continue

        inspected += 1
        declared = _sidecar_allowlist(path)
        atoms = find_atoms(text, text)
        # One text element per line, not Markdown: every line starts a block of its own.
        scan = classifier.scan(text, lines_are_blocks=True)
        if atoms:
            numeric_output.add(path.stem)
        elif not text.strip():
            # No text at all, in a format that has a text layer. matplotlib's default
            # `svg.fonttype` is 'path', which draws every label as outlines — so an SVG full
            # of annotations reads as empty, `figures_checked` counted it, and a figure
            # nobody had read looked read. Both halves of G3 were defeated by that one
            # setting, since a script whose figure yields no atoms is also not "drawing
            # numbers" and its results check dropped from FAIL to WARN.
            unreadable.add(path.stem)
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="figure-no-text-layer",
                    message=say(
                        "{file} is a {suffix} but contains no text at all, so "
                        "nothing in it was checked",
                        file=path.name,
                        suffix=suffix,
                    ),
                    path=path,
                    hint=say(
                        "{how}; for a figure that genuinely has no text, declare it in "
                        "{stem}.guard.yaml under `no_text` with a reason",
                        how=_text_layer_hint(path),
                        stem=path.stem,
                    ),
                )
            )
        for atom in _unbound(atoms, text, allowed, declared, classifier, scan):
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="figure-number-unbound",
                    message=say(
                        "{text} appears in {file} but matches no results value",
                        text=repr(atom.text),
                        file=path.name,
                    ),
                    path=path,
                    context=cut(atom.line_text.strip(), 160),
                    hint=_unbound_hint(atom.text, path.stem),
                )
            )

    for script in scripts:
        # The source check is the one that catches a script which reads the results and
        # still types one annotation by hand. It runs whatever the script does next.
        report = report.merge(check_figure_source(script, classifier))

        if _reads_results(script.read_text(encoding="utf-8", errors="replace")):
            continue
        draws_numbers = script.stem in numeric_output
        # "Draws no numbers" is only a reason to soften this when someone actually looked.
        # A figure whose text could not be read is not a figure without numbers, and the
        # softening used to apply to both — so on a machine without pdftotext, or with
        # matplotlib's default outlined SVG text, a script that ignores the results and
        # types numbers anyway dropped to a warning.
        unknown = script.stem in unreadable
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="figure-script-ignores-results",
                # A figure with no numbers in it — a flow diagram, a map — has no reason to
                # read the results, so that case is advice rather than a verdict. A figure
                # that does print numbers while its script never opens the results file is
                # drawing them from somewhere nothing downstream can check.
                severity=FAIL if (draws_numbers or unknown) else WARN,
                message=(
                    say("{file} prints numbers but never reads the results file", file=script.name)
                    if draws_numbers
                    else say(
                        "{file} never reads the results file, and its output could "
                        "not be read to see whether that matters",
                        file=script.name,
                    )
                    if unknown
                    else say("{file} never reads the results file", file=script.name)
                ),
                path=script,
                hint="take every annotated value from results/ so the figure cannot go stale",
            )
        )

    return report.with_counts(
        figure_scripts=len(scripts),
        figures_checked=inspected - len(unreadable & {p.stem for p in scripts}),
        figures_opaque=opaque,
        figures_unreadable=len(unreadable),
    )


#: The suffixes of a figure script by its language, as a hint names the call to make.
_R_SCRIPTS = frozenset({".r", ".rmd"})
_PYTHON_SCRIPTS = frozenset({".py"})


def _drawn_by(figure: Path) -> tuple[str | None, Path | None]:
    """The language of the script that drew `figure`, "r" or "python", and the script where
    one is known: the script of the same name beside it, or else the one its render
    manifest names, or else the scripts beside it that name the figure's file. No language
    where none says, where they differ, or where a Quarto or Julia script drew it. The hints
    named Python's call and matplotlib's setting to the author of an R figure script
    (Drug_Japan D8)."""
    from manuscript_guard.render import read

    beside = sorted(path for path in figure.parent.iterdir()
                    if path.suffix.lower() in SCRIPT_SUFFIXES and path.is_file())  # fmt: skip
    # By the suffix in any case: `forest.R` as R writes it, which a lower-case one misses on
    # a system whose file names keep their case.
    scripts = [path for path in beside if path.stem == figure.stem]
    if not scripts:
        recorded = (read(figure) or {}).get("rendered_by")
        if isinstance(recorded, str) and figure.with_name(recorded).is_file():
            scripts = [figure.with_name(recorded)]
    if not scripts:
        scripts = [path for path in beside
                   if figure.name in path.read_text(encoding="utf-8", errors="replace")]
    languages = {"r" if path.suffix.lower() in _R_SCRIPTS
                 else "python" if path.suffix.lower() in _PYTHON_SCRIPTS else None
                 for path in scripts}  # fmt: skip
    if len(languages) != 1:
        return None, None
    return languages.pop(), scripts[0] if len(scripts) == 1 else None


def _shown(path: Path, root: Path) -> str:
    """A path as `_record_hint` names it: from the project's root, or by its name outside it.
    Apart from the hint, since `tools/finding_patterns.py` reads every return of a function,
    a nested one's too, as what the hint can be."""
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.name


def _record_hint(raster: Path, vector: Path, root: Path) -> str:
    """How the script that drew `raster` records that it drew `vector` in the same run: the
    call in its own language, or both where its language is not known. R's is named with
    the paths from the project's root, as `mg_emitter()` takes its script's."""
    language, script = _drawn_by(raster)
    called = _shown(script, root) if script is not None else _shown(raster.with_suffix(".R"), root)
    python = "manuscript_guard.render.record(__file__, *outputs)"
    r = f'mg_record("{called}", "{_shown(vector, root)}", "{_shown(raster, root)}")'
    either = say(
        "call {python} at the end of a Python figure script, or {r} at the end of an R one",
        python=python,
        r=r,
    )
    said = {"python": say("call {python} at the end of the figure script", python=python),
            "r": say(
                "call {r}, of the manuscriptguard R package, at the end of the figure script", r=r
            )}.get(language or "", either)  # fmt: skip
    return say(
        "{said}, so the pairing is recorded rather than assumed from the filename", said=said
    )


def _text_layer_hint(figure: Path) -> str:
    """How the script that drew `figure` keeps its text as text: matplotlib's setting, or in
    R a device that writes text (Basile, 2026-12-10, "svglite, else pdf()"): base R's svg()
    draws it as outlines, svglite writes it as text, and ggsave() uses svglite for an .svg
    where it is installed; else pdf() or cairo_pdf(), which keep a text layer."""
    python = say(
        "matplotlib draws text as outlines unless you set rcParams['svg.fonttype'] = 'none'"
    )
    r = say(
        "R's svg() device draws text as outlines: draw the SVG with svglite::svglite(), which "
        "ggsave() uses for .svg where svglite is installed, or else a PDF with pdf() or "
        "cairo_pdf(), which keep a text layer"
    )  # fmt: skip
    both = say("{python}; {r}", python=python, r=r)
    return {"python": python, "r": r}.get(_drawn_by(figure)[0] or "", both)


def _unbound(atoms, text: str, allowed: set[str], declared: frozenset[str], classifier,
             scan) -> list:  # fmt: skip
    """The atoms of a figure's `text` that match no display of the results and no entry of its
    sidecar (`is_allowed`), and that classify as nothing."""
    out = []
    for atom in atoms:
        if is_allowed(atom, text, allowed, declared):
            continue
        if classifier.classify(atom, None, scan).kind != UNCLASSIFIED:
            continue
        out.append(atom)
    return out


def is_allowed(atom, text: str, allowed: set[str], declared: frozenset[str] = frozenset()) -> bool:
    """Whether a number drawn in `text` is a display of the results or an entry of the sidecar,
    each sign written as `_signed` writes it: alone, or with what is typed against it in
    Chinese, Japanese or Korean, a label declared as it is drawn, "2019年"
    (`text.tokens.written`)."""
    drawn = [_signed(one) for one in (atom.text, *written(atom, text))]
    return any(one in allowed or one.replace(",", "") in allowed or one in declared
               for one in drawn)  # fmt: skip


def _unbound_hint(drawn: str, stem: str) -> str:
    """What to do of a number a figure draws that nothing allows: draw it from the results,
    or declare it, spelt as the comparison reads it (`_signed`). The hint said "declare it",
    and the author declared the label as the script typed it, with a hyphen, while the text
    layer held U+2212; where the figure's text spells the number with another dash, the hint
    names that character too (Drug_Japan D37)."""
    import unicodedata

    others = sorted({c for c in drawn if c != "-" and _signed(c) == "-"})
    spelt = [say(
        "the figure's text has U+{code} {name} where the declaration has the hyphen",
        code=format(ord(c), "04X"),
        name=unicodedata.name(c),
    ) for c in others]  # fmt: skip
    return in_turn([
        say(
            "draw the annotation from results rather than typing it and re-render; if it is an "
            'axis tick or scale label, declare it in {stem}.guard.yaml as `value: "{signed}"` '
            "with a reason",
            stem=stem,
            signed=_signed(drawn),
        ),
        *spelt,
    ])  # fmt: skip


def _sidecar_allowlist(figure: Path) -> frozenset[str]:
    """Axis ticks and scale labels, declared once per figure and reviewable.

    A figure legitimately contains numbers that are neither results nor prose conventions:
    the ticks on its axes. Rather than weakening the gate for every number in every figure,
    those are declared in a sidecar next to the figure, with a reason, so the exemption is
    small, explicit and visible in review.
    """
    sidecar = figure.with_name(f"{figure.stem}.guard.yaml")
    return _allowed_ticks(entry for entry, _why in _declared(sidecar, "allow"))


def _allowed(displays) -> set[str]:
    """The displays of the results a figure's number may be, with and without separators of
    thousands, each sign written as `_signed` writes it."""
    signed = [_signed(display) for display in displays]
    return {*signed, *(display.replace(",", "") for display in signed)}


def _allowed_ticks(entries) -> frozenset[str]:
    """A sidecar's entries, each sign written as `_signed` writes it."""
    return frozenset(_signed(entry) for entry in entries)


#: The characters a figure's text layer may spell a sign or a range with where a script typed
#: a hyphen, each folded to the hyphen (`_signed`): the minus sign matplotlib draws before a
#: negative tick and R's pdf device draws for every hyphen, the hyphen and the non-breaking
#: hyphen of Unicode, the figure dash and the en dash of a range ("20–29"). The em dash is
#: left out: it sets off a clause, and stands for no sign and no range.
_DASHES = str.maketrans(dict.fromkeys(
    "\N{MINUS SIGN}\N{HYPHEN}\N{NON-BREAKING HYPHEN}\N{FIGURE DASH}\N{EN DASH}", "-"))  # fmt: skip


def _signed(number: str) -> str:
    """`number` with each dash-like character of `_DASHES` written as a hyphen, the same on
    both sides: in the figure's text and in a display of the results or an entry of its
    sidecar. A figure saved with its text kept as text holds the U+2212 matplotlib draws
    before a negative tick, and an entry typed "-1.0", or a display of the results, did not
    allow it. R's pdf device draws a legend's "20-29" with U+2212 as well, and an en dash
    typed in a label, "20–29", was another number than the "20-29" its sidecar declared, and
    the reverse (Drug_Japan D37). A full-width form is read as the plain one."""
    return folded(number).translate(_DASHES)


def _declared(sidecar: Path, section: str) -> list[tuple[str, str]]:
    """`(value, why)` pairs from a `.guard.yaml`, refusing any entry with no reason.

    Every hint in this gate and both module docstrings say a declaration carries a reason.
    `why` was optional in the code, so `- value: '1'` on its own exempted a number with no
    argument recorded anywhere — which is the shape of allowlist the whole design is
    written against. An entry without one is ignored rather than honoured: an exemption
    nobody justified is an exemption nobody can review.

    A sidecar that is not UTF-8 is refused in the sentence the project's files are refused
    in, which names it (`contracts.read_text`), where G3 "could not run" under the name of
    the error, as a fault of the tool. One that does not parse declares nothing, as before.
    """
    import yaml

    from manuscript_guard.contracts import read_text

    if not sidecar.exists():
        return []
    try:
        document = yaml.safe_load(read_text(sidecar)) or {}
    except yaml.YAMLError:
        return []
    out = []
    # A section that is no list, `allow_estimates: 5`, holds no entry: iterating it raised,
    # and the gate errored (round 1 of #288).
    items = document.get(section) if isinstance(document, dict) else None
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict) or "value" not in item:
            continue
        why = str(item.get("why", "")).strip()
        if why:
            out.append((str(item["value"]), why))
    return out


SVG_NS = "{http://www.w3.org/2000/svg}"
# Plotting libraries stamp a render timestamp and their own version into the SVG. Neither
# is figure content, and the timestamp changes on every render — which would also make a
# figure's review permanently out of date. Both are excluded here and by content_digest().
_METADATA_TAGS = {f"{SVG_NS}metadata", f"{SVG_NS}desc", f"{SVG_NS}title", "metadata"}


_ID_REFERENCE = re.compile(r"#([A-Za-z_][\w:.-]*)")


def _canonicalise_ids(root: ET.Element) -> None:
    """Rename generated element ids to id0, id1, … in document order.

    Matplotlib names its reusable path definitions with a random suffix — `id="mfd722ab4a3"`
    — regenerated on every render. Two renders of an identical figure therefore differ in
    every id and in every reference to one. Without this, no digest of the file is stable,
    and a review would go stale the moment the build ran, which trains an author to stop
    reading the gate. Renaming in document order keeps the digest sensitive to structure
    and content while blind to naming.
    """
    mapping: dict[str, str] = {}
    for element in root.iter():
        identifier = element.get("id")
        if identifier is not None and identifier not in mapping:
            mapping[identifier] = f"id{len(mapping)}"
    if not mapping:
        return
    for element in root.iter():
        identifier = element.get("id")
        if identifier in mapping:
            element.set("id", mapping[identifier])
        for key, value in list(element.attrib.items()):
            if "#" in value:
                element.set(
                    key,
                    _ID_REFERENCE.sub(lambda m: "#" + mapping.get(m.group(1), m.group(1)), value),
                )


def content_digest(figure: Path, *, legacy: bool = False) -> str:
    """Digest of what the figure shows, ignoring how it was rendered.

    Used by the review gate to tell "this figure changed" from "this figure was rendered
    again". Two things have to be normalised away first: the render timestamp that
    plotting libraries stamp into the metadata, and their randomly generated element ids.
    In a PDF, its dates and its generated `/ID` (`_pdf_content`).

    Covers **every rendered format of the figure**, not just the one the reviewer looked at.
    G10 used to digest the vector alone, because that is the file it can read — but the
    .docx embeds the raster, so the picture that actually ships was under no review
    currency at all: replace the PNG and the review stayed green. Reviewing the SVG and
    shipping a different PNG is the whole of that gap.

    `legacy` gives the digest as it was taken before a PDF's dates were left out, its bytes
    whole, which a review recorded then still holds (Drug_Japan D18). The gate accepts
    either; `review --record-figure` writes the other.
    """
    import hashlib

    # Matched by comparing stems, not by globbing one. `Path.glob` reads its argument as a
    # pattern, and a stem is a filename: `panel[a].svg` made the glob match nothing at all —
    # not even the figure itself — so the raster sibling was silently dropped and replacing
    # it changed no digest. That is the gap this function was widened to close, reopened by
    # a bracket, which is an ordinary thing to put in a filename.
    #
    # `is_file()` because a FIFO in `figures/` blocks a read forever on Linux and macOS, and
    # nothing in the gate runner bounds wall-clock time.
    siblings = sorted(
        path
        for path in figure.parent.iterdir()
        if path.stem == figure.stem
        and path.suffix.lower() in TEXT_FORMATS | OPAQUE_FORMATS
        and path.is_file()
    )
    if len(siblings) > 1:
        combined = hashlib.sha256()
        for path in siblings:
            combined.update(path.name.encode("utf-8"))
            combined.update(_one_digest(path, legacy=legacy).encode("ascii"))
        return combined.hexdigest()
    return _one_digest(figure, legacy=legacy)


def _one_digest(figure: Path, *, legacy: bool = False) -> str:
    import hashlib

    if figure.suffix.lower() == ".pdf" and not legacy:
        return hashlib.sha256(_pdf_content(figure.read_bytes())).hexdigest()
    if figure.suffix.lower() == ".svg":
        try:
            root = ET.fromstring(figure.read_text(encoding="utf-8", errors="replace"))
        except ET.ParseError:
            return hashlib.sha256(figure.read_bytes()).hexdigest()
        for parent in root.iter():
            for child in list(parent):
                if child.tag in _METADATA_TAGS:
                    parent.remove(child)
        _canonicalise_ids(root)
        return hashlib.sha256(ET.tostring(root, encoding="utf-8")).hexdigest()
    return hashlib.sha256(figure.read_bytes()).hexdigest()


#: A PDF string, as the dates of its information dictionary are written: literal, with
#: brackets inside it balanced or escaped, or in hexadecimal.
_PDF_STRING = rb"(?:\((?:[^()\\]|\\.|\((?:[^()\\]|\\.)*\))*\)|<[0-9A-Fa-f\s]*>)"
#: A date a PDF renderer stamps outside its streams, and the `/ID` it generates for the file.
_PDF_STAMPS = re.compile(
    rb"(/(?:CreationDate|ModDate))\s*" + _PDF_STRING + rb"|(/ID)\s*\[\s*" + _PDF_STRING
    + rb"\s*" + _PDF_STRING + rb"\s*\]",
    re.DOTALL,
)  # fmt: skip
#: A stream's body, from its keyword to `endstream`, and the dictionary before it, back to
#: the `obj` that opens it.
_PDF_STREAM = re.compile(rb"(?<!end)stream(?:\r\n|\n|\r)(.*?)endstream", re.DOTALL)
_PDF_OBJ = re.compile(rb"\bobj\b")
#: The dates of XMP metadata, as an element or as an attribute.
_XMP_DATES = re.compile(
    rb"(<(xmp:(?:CreateDate|ModifyDate|MetadataDate))\b[^>]*>)[^<]*(</\2\s*>)"
    rb"|(\bxmp:(?:CreateDate|ModifyDate|MetadataDate)\s*=\s*)(?:\"[^\"]*\"|'[^']*')"
)


def _pdf_content(data: bytes) -> bytes:
    """A PDF's bytes without what a renderer stamps on every run: the dates of its
    information dictionary, `/CreationDate` and `/ModDate`, its generated `/ID`, and the
    dates of its XMP metadata where an uncompressed metadata stream holds them.

    R's pdf device writes both dates, so two renders of an unchanged figure gave two
    digests, and every signed review of the project read "has changed since it was
    reviewed" after a re-render in which five of six figures had not changed (Drug_Japan
    D18). The dates and the `/ID` are left out only outside the streams, where a renderer
    writes them, and in an object stream, where cairo packs them (`_objects_unstamped`); the
    XMP dates only in a stream whose dictionary says `/Type /Metadata` and names no filter.
    A page's content stream is digested as it is, so that a figure
    drawn otherwise, a label or a mark, still gives another digest. What else is generated
    on each run, a date of another length that moves the offsets after it, or an XMP
    document's own identifiers, still does (Known gaps).
    """

    def unstamped(text: bytes) -> bytes:
        return _PDF_STAMPS.sub(lambda m: m.group(1) or m.group(2), text)

    out, at = [], 0
    for found in _PDF_STREAM.finditer(data):
        before = data[at : found.start(1)]
        opened = list(_PDF_OBJ.finditer(before))
        dictionary = before[opened[-1].end() :] if opened else before
        out.append(unstamped(before))
        body = found.group(1)
        if re.search(rb"/Type\s*/Metadata\b", dictionary) and b"/Filter" not in dictionary:
            body = _XMP_DATES.sub(lambda m: m.group(1) + m.group(3) if m.group(1)
                                  else m.group(4) + b'""', body)  # fmt: skip
        elif re.search(rb"/Type\s*/ObjStm\b", dictionary):
            body = _objects_unstamped(body, dictionary, unstamped)
        out.append(body)
        at = found.end(1)
    out.append(unstamped(data[at:]))
    return b"".join(out)


def _objects_unstamped(body: bytes, dictionary: bytes, unstamped) -> bytes:
    """An object stream's body, its objects read and their stamps left out, where it is
    compressed by Flate alone: cairo, which R's `cairo_pdf()` draws with, packs the
    information dictionary there. Its bytes as they are where nothing is left out of it or
    it cannot be read, so that a PDF with no stamps keeps the digest it had."""
    import zlib

    from manuscript_guard.safexml import MAX_PART_BYTES

    filters = re.findall(rb"/Filter\s*(?:\[\s*)?((?:/\w+\s*)+)", dictionary)
    if [name.strip() for name in filters] not in ([], [b"/FlateDecode"]):
        return body
    if filters:
        inflate = zlib.decompressobj()
        try:
            # The line end before `endstream` is no part of the data, and is let through.
            objects = inflate.decompress(body, MAX_PART_BYTES)
        except zlib.error:
            return body
        # Inflated no further than an Office part may grow: a few bytes of a crafted figure
        # would otherwise fill the memory of `check`. A stream that grows past it is digested
        # as its bytes, unread.
        if inflate.unconsumed_tail:
            return body
    else:
        objects = body
    left = unstamped(objects)
    return body if left == objects else b"objects " + left


#: What an SVG holds as text and never draws: a stylesheet and a script. svglite writes
#: `stroke: #000000; stroke-miterlimit: 10.00;` in a `<style>` at the head of every figure,
#: which G3 read as two numbers the figure drew. Kept apart from `_METADATA_TAGS`, which the
#: review's digest also leaves out: a stylesheet changes what the figure looks like.
_NOT_DRAWN = {f"{SVG_NS}style", f"{SVG_NS}script", "style", "script"}


def _svg_content_nodes(root: ET.Element, *, drawn_only: bool = True):
    """The elements of an SVG below `root` that hold its content: not its metadata, and,
    with `drawn_only`, not its stylesheets and scripts either."""
    skipped = _METADATA_TAGS | _NOT_DRAWN if drawn_only else _METADATA_TAGS
    for node in root:
        if node.tag in skipped:
            continue
        yield node
        yield from _svg_content_nodes(node, drawn_only=drawn_only)


def _extract_text(path: Path, *, drawn_only: bool = True) -> str | None:
    """The text of a figure: an SVG's elements' text, the values of their attributes left
    out, or a PDF's text layer. `drawn_only` False keeps an SVG's stylesheets and scripts,
    for the blind check, which looks for a name anywhere a reader of the file could see it."""
    if path.suffix.lower() == ".svg":
        try:
            root = ET.fromstring(path.read_text(encoding="utf-8", errors="replace"))
        except ET.ParseError:
            return None
        return "\n".join(
            node.text
            for node in _svg_content_nodes(root, drawn_only=drawn_only)
            if node.text and node.text.strip()
        )

    # The same poppler-then-pypdf chain the literature reader uses. This had only the
    # poppler half, which was wrong twice on a machine with pypdf and no pdftotext: the
    # figure was reported `figure-unreadable` while the project's literature PDFs read
    # fine, and — less visibly — `figure-script-ignores-results` quietly fell from FAIL to
    # WARN, because deciding that a script "draws numbers" requires having read the
    # rendered figure first. A script that ignores the results and types numbers anyway
    # only warned there.
    from manuscript_guard.literature.sources import UnreadableSource, _read_pdf

    try:
        return _read_pdf(path)
    except UnreadableSource:
        return None
