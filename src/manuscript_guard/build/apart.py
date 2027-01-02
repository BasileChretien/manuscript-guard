"""A box the journal takes as a file of its own is built as one.

A journal's profile may say of a box, its highlights or its key points, `file: separate`:
the submission system has a slot for it, and the manuscript is not to print it. The build
then leaves the box's section out of the manuscript, its heading with everything under it,
and writes it as a document beside the manuscript, `build/<id>.docx`, which the submission
pack takes (F12 of the Known-gaps triage; Basile, 2026-12-10).

The cut is made in every build, so that the document a co-author reads is the one that is
sent; `import` builds its reference the same way, and leaves the box alone in the source.
`check` reads the box where it is written, in the manuscript's source, as before.

A LaTeX manuscript's box, and a Markdown manuscript's built as LaTeX, are set apart as
`build/apart_latex.py` says, as a document of their own (Basile, 2026-12-14).

A box set apart holds text only. One that places a table or a figure, or cites a work, is
refused: the display would be numbered in the box's file and the manuscript's numbers
counted against the source without it, and a citation needs the reference list the box's
file does not print.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, replace
from pathlib import Path

from manuscript_guard.build import offline, pandoc_run
from manuscript_guard.contracts._schema import read_text
from manuscript_guard.findings import Report
from manuscript_guard.text.blocks import find_headings
from manuscript_guard.text.boxes import BoxRule, box_of, box_rules
from manuscript_guard.text.masking import front_matter_end
from manuscript_guard.text.placeholders import BLOCK_NAMESPACES, PLACEHOLDER
from manuscript_guard.text.sections import scannable

#: A picture as Markdown writes one, which a box set apart may not hold.
_PICTURE = re.compile(r"!\[[^\]\n]*\]\(")
#: The files the last build set apart, by name, kept beside them: what the next build
#: removes where it writes them no more.
_WRITTEN = "boxes-set-apart.json"


def _refused(source: str) -> str | None:
    """What a box's source holds that a file of its own cannot, or None: a table or a
    figure placed, read as the build reads a placeholder, spaced or not, or a picture."""
    if any(found["ns"] in BLOCK_NAMESPACES for found in PLACEHOLDER.finditer(source)):
        return "a table or a figure"
    return "a picture" if _PICTURE.search(source) else None


@dataclass(frozen=True)
class Apart:
    """A box cut from the manuscript: whose it is, the file it was written in, its text as
    built, its heading first, and the file as it is written with nothing in it but the box, each
    line at its number."""

    id: str
    path: Path
    text: str
    read: str


class SetApartError(Exception):
    """A box that cannot be set apart, said as the build says a refusal."""


def separate_rules(project) -> list[BoxRule]:
    """The boxes the target journal's profile takes as files of their own; none where no
    journal is chosen or its profile cannot be read, which G4 says."""
    from manuscript_guard.gates.journal import _profile

    try:
        document = _profile(project)
    except Exception:  # noqa: BLE001 - the profile's own check says what is wrong with it
        return []
    if not isinstance(document, dict):
        return []
    return [rule for rule in box_rules(document)[0] if rule.separate]


def spans(text: str, rules: list[BoxRule]) -> list[tuple[int, int, BoxRule]]:
    """Where each box of `rules` stands in a Markdown text: from its heading to the next
    heading of its level or above, or the end. A box inside another is the outer one's."""
    head = front_matter_end(text)
    read = re.sub(r"[^\n]", " ", text[:head]) + scannable(text[head:])
    headings = find_headings(read)
    found: list[tuple[int, int, BoxRule]] = []
    for at, heading in enumerate(headings):
        if found and heading.start < found[-1][1]:
            continue
        rule = box_of(heading.title, rules)
        if rule is None:
            continue
        end = next((later.start for later in headings[at + 1 :] if later.level <= heading.level),
                   len(text))  # fmt: skip
        found.append((heading.start, end, rule))
    return found


def _without(text: str, cut: list[tuple[int, int, BoxRule]], *, numbered: bool = False) -> str:
    """`text` with each box cut out; `numbered`, with its line ends left, so that each line of
    the paper below it is at its number (review of #1350)."""
    kept, at = [], 0
    for start, end, _rule in cut:
        kept.append(text[at:start])
        if numbered:
            kept.append("\n" * text.count("\n", start, end))
        at = end
    return "".join(kept) + text[at:]


def set_apart(project, ordered: list) -> tuple[list, list[Apart]]:
    """The manuscript's files with each box that goes to a file of its own cut out, in the
    text as built and in the text as written (`Assembled.read`, which the build's reading
    of pandoc is compared with); and the boxes cut. `SetApartError` where a box holds what
    a file of its own cannot, or where the two texts do not hold the same boxes."""
    from manuscript_guard.zotero import find_citations

    rules = separate_rules(project)
    if not rules:
        return ordered, []
    kept: list = []
    boxes: list[Apart] = []
    for one in ordered:
        written = read_text(one.path)
        built, typed = spans(one.text, rules), spans(written, rules)
        if [rule.id for _s, _e, rule in built] != [rule.id for _s, _e, rule in typed]:
            raise SetApartError(
                f"{one.path.name}: a box the journal takes as a file of its own is not the "
                "same section once the values are in as it is written; its heading may hold "
                "a binding"
            )
        if not built:
            kept.append(one)
            continue
        for (start, end, rule), (from_, to, _rule) in zip(built, typed, strict=True):
            source = scannable(written)[from_:to]
            what = _refused(source)
            if what is not None:
                raise SetApartError(
                    f"{one.path.name}: the box {rule.id!r} goes to a file of its own "
                    f"(`file: separate` in the journal's profile) and holds {what}, which "
                    "would be numbered apart from the manuscript's; take it out of the box"
                )
            if find_citations(source, one.path):
                raise SetApartError(
                    f"{one.path.name}: the box {rule.id!r} goes to a file of its own "
                    "(`file: separate` in the journal's profile) and cites a work, whose "
                    "reference the box's file would not print; take the citation out of the box"
                )
            alone = "\n" * written.count("\n", 0, from_) + written[from_:to]
            boxes.append(Apart(rule.id, one.path, one.text[start:end].strip() + "\n", alone))
        kept.append(replace(one, text=_without(one.text, built),
                            read=_without(written, typed, numbered=True)))  # fmt: skip
    return kept, boxes


def box_path(document: Path, box_id: str) -> Path:
    """Where the box `box_id` of the manuscript `document` is written: beside it."""
    return document.with_name(f"{box_id}.docx")


def _header(language: str) -> str:
    """What stands above a box's text in the file pandoc makes its document of."""
    return f"---\nlang: {language}\n---\n\n"


def _by_id(boxes: list[Apart]) -> dict[str, list[Apart]]:
    """The sections of each box, which go to one file."""
    found: dict[str, list[Apart]] = {}
    for box in boxes:
        found.setdefault(box.id, []).append(box)
    return found


def misread(boxes: list[Apart], language: str, pandoc: str, root: Path) -> str | None:
    """What the build says where pandoc reads a box's file otherwise than the gates read the box,
    or None: what it asks of the paper (`reading.misreading`), whose text the box is no longer in.
    It was not asked, and `highlights.docx` was written without the words between two signs."""
    from manuscript_guard.build.reading import TexLeftOut, misreading

    for box_id, sections in _by_id(boxes).items():
        header, texts = _header(language), [box.text for box in sections]
        differs = misreading(header + "\n".join(texts), header,
                             [(box.path.name, box.read) for box in sections], pandoc, root,
                             built=texts)  # fmt: skip
        if differs is None:
            continue
        macro = isinstance(differs, TexLeftOut) and differs.startswith("as TeX")
        return (
            f"in the box {box_id!r}, which goes to a file of its own (`file: separate` in the "
            f"journal's profile), pandoc reads {differs}. "
            + ("A macro is applied in that file only where the box defines it. " if macro else "")
            + "The gates judged the box as they read it, so no document is built."
        )
    return None


def write_boxes(project, boxes: list[Apart], output: Path, reference: Path, pandoc: str,
                language: str, *, fetches: bool = False) -> tuple[list[Path], Report]:  # fmt: skip
    """Each box as a document beside `output`, several sections of one box in one file, made
    by pandoc with the manuscript's reference document, one someone changed kept first
    (`kept`). A picture on the web is fetched where the build `fetches`, and else refused, as
    the paper's own (`offline.py`): `_refused` does not see each way of writing one. Raises
    `SetApartError` where pandoc fails. With them, what pandoc warned of, as for the paper: a
    picture it could not reach is not in the file."""
    from manuscript_guard.build import kept
    from manuscript_guard.build.document import pandoc_warned
    from manuscript_guard.build.elsewhere import refuse_elsewhere

    written: list[Path] = []
    warned = Report()
    for box_id, sections in _by_id(boxes).items():
        target = box_path(output, box_id)
        source = target.with_suffix(".md")
        made = _header(language) + "\n".join(box.text for box in sections)
        refuse_elsewhere(made, project.root.resolve(), pandoc, offline=not fetches)
        source.write_text(made, encoding="utf-8", newline="\n")
        command = [pandoc, "--standalone", str(source.resolve()), "-o", str(target.resolve()),
                   f"--reference-doc={reference.resolve()}"]  # fmt: skip
        kept.make_way(project, target)
        finished = pandoc_run.run(command, cwd=project.root.resolve(), timeout=300,
                                  env=None if fetches else offline.environment())  # fmt: skip
        refusal = None if fetches else offline.stopped(finished.stderr)
        if refusal is not None:
            target.unlink(missing_ok=True)
            raise refusal
        if finished.returncode != 0:
            raise SetApartError(f"pandoc failed on the box {box_id!r}:\n{finished.stderr.strip()}")
        kept.written(project, target)
        written.append(target)
        warned = warned.merge(pandoc_warned(finished.stderr, target))
    return written, warned


def written_before(folder: Path) -> set[str]:
    """The names of the boxes' files the last build wrote into `folder`."""
    try:
        names = json.loads((folder / ".cache" / _WRITTEN).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    if not isinstance(names, list):
        return set()
    return {name for name in names if isinstance(name, str)}


def sweep(project, output: Path, written: list[Path], stamp_suffix: str) -> None:
    """Take away each box's file an earlier build wrote beside `output` and this one did not,
    with its stamp and its Markdown, and record what this one wrote: a box that is gone
    from the source, or no longer set apart, left a file that went stale with no build to
    clear it (round 1 of #1016). One someone changed is kept under a name of its own."""
    from manuscript_guard.build.kept import take_away

    folder = output.parent
    here = {path.name for path in written}
    for name in written_before(folder) - here:
        if Path(name).name != name or not name.endswith(".docx"):
            continue  # only a file's own name, of the kind the build writes
        old = folder / name
        take_away(project, old)
        for path in (old.with_name(name + stamp_suffix), old.with_suffix(".md")):
            if path.is_file():
                path.unlink()
    record = folder / ".cache" / _WRITTEN
    if here or record.exists():
        record.parent.mkdir(parents=True, exist_ok=True)
        record.write_text(json.dumps(sorted(here)), encoding="utf-8")


def boxes_for(project, document: Path) -> list[Path]:
    """The files of the boxes set apart that belong with `document`: each one beside it, or
    else in `build/`, for a box the profile takes as a file of its own. Beside a PDF, the
    LaTeX routes', each box's PDF, which only its own compile writes there
    (`apart_latex.py`)."""
    pdf = document.suffix.lower() == ".pdf"
    folders = (document.parent,) if pdf else (document.parent, project.path("build"))
    found = []
    for rule in separate_rules(project):
        for folder in folders:
            candidate = folder / f"{rule.id}{'.pdf' if pdf else '.docx'}"
            if candidate.is_file():
                found.append(candidate)
                break
    return found
