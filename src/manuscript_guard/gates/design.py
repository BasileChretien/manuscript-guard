"""G12 — was there a plan before there was an analysis?

The strongest thing anyone can do for the credibility of a result is to write down what
they intended to do before they did it. Not because deviating is wrong — most real analyses
deviate — but because a deviation that was declared is a decision, and a deviation nobody
recorded is indistinguishable from having tried several things and reported the best one.

This gate **warns and never blocks**, by explicit decision. Blocking would be the stronger
discipline and it would be unworkable: exploratory work is real work, and a gate that
prevents you writing code until a plan is agreed is a gate that gets bypassed on the first
afternoon it costs you something.

So it does the useful part instead. It notices that analysis code exists with no plan behind
it, and it insists that the plan's sections say something rather than existing. A plan whose
"Deviations from the plan" heading is empty is a plan nobody has revisited, which is the
common case and the one worth naming.

And it notices a plan changed after the results were known. The emitter keeps the plan as it
stood the first time results were written (`design/plan.frozen.yaml`, never overwritten),
counts of what the data hold, on which the plan is settled, aside (`emit.counts_only`). A plan
that differs from that copy with no new entry under its Deviations is a plan rewritten after
the results with nothing said, which is the pattern of a hypothesis fitted to its results; a
warning, as everything here. A copy kept when results were already written says so, and is
a warning too: whether the plan came first cannot then be told.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path
from typing import Any

from manuscript_guard.contracts._schema import ContractError, read_structured
from manuscript_guard.contracts.dictionary import load_dictionary
from manuscript_guard.contracts.project import Project
from manuscript_guard.contracts.results import Results
from manuscript_guard.digests import source_digest_matches
from manuscript_guard.emit import FEASIBILITY, FROZEN_PLAN, QUALITY, counts_only
from manuscript_guard.findings import FAIL, INFO, WARN, Finding, Report
from manuscript_guard.gates.methods import analysis_digests
from manuscript_guard.said import ours, say
from manuscript_guard.shipped import shipped_yaml
from manuscript_guard.text.attributes import heading_identifier
from manuscript_guard.text.blocks import list_items
from manuscript_guard.text.inline import code_spans
from manuscript_guard.text.masking import mask
from manuscript_guard.text.sections import Section, split_sections, subsections

GATE = "G12"
PLAN = Path("design") / "plan.md"

#: The heading of the plan's list of the results the paper will report. Not one of the seven:
#: a plan without it says nothing to hold the results to.
PLANNED = r"(?i)\bplanned results?\b"

#: What a planned result's code span holds: a key as the analysis emits it, `ror.point`, or
#: as the manuscript binds it, `results.ror.point`, `results.dose`; or a group of keys,
#: `ror.*`. A span with no dot is code, not a key: `glm`, `R`. Bound, a key needs none: the
#: prefix is never part of it (round 1 of #305).
_PLANNED_KEY = re.compile(
    r"results\.([A-Za-z_][\w-]*(?:\.[\w-]+)*)|([A-Za-z_][\w-]*(?:\.[\w-]+)+)"
)
_PLANNED_GROUP = re.compile(r"(?:results\.)?([A-Za-z_][\w-]*(?:\.[\w-]+)*)\.\*")
_BLANK_LINE = re.compile(r"\n[ \t]*\n")


@dataclass(frozen=True)
class Planned:
    """A result the plan says the paper will report: its key, or the stem of a group of
    keys, and the line it is listed on."""

    key: str
    group: bool
    line: int

# A section that exists but says nothing useful.
_EMPTY = re.compile(r"^\s*(?:tbd|todo|n/?a|-+|\.+|see below)?\s*$", re.IGNORECASE)


DESIGNS = Path(__file__).parent.parent / "data" / "study_types.yaml"
#: The `study_type` of a study none of the table's designs is: a narrative review. It
#: settles the
#: choice of design and asks for nothing of its own: the plan is asked for the seven
#: sections, and G5 for no guideline, as of a paper that names no design.
OTHER = "other"


@lru_cache(maxsize=1)
def _table() -> dict:
    """`data/study_types.yaml`, read once in a process: it was read again at each call, two
    to a `check` from `required_for` alone. Its readers only read it."""
    return shipped_yaml(DESIGNS)


def study_types() -> dict:
    """Each study design, the plan sections it needs beyond the seven, and its guidelines."""
    return _table()["types"]


def extensions(guideline: str) -> tuple[str, ...]:
    """The names a guideline counts by beyond its own: its published extensions, as the
    table's `extensions` names them (none for a guideline it does not list)."""
    return tuple((_table().get("extensions") or {}).get(guideline, {}).get("names", ()))


def every_plan() -> tuple[tuple[str, str, str], ...]:
    """The seven sections every plan has, each as its id, the pattern its heading is matched
    by (loosely, since an author's headings are their own), and what it has to say: the
    table's `every_plan`."""
    return tuple((s["id"], s["heading"], s["says"]) for s in _table()["every_plan"])


def _required() -> tuple[tuple[str, str, str], ...]:
    """`REQUIRED`, the seven sections every plan has, taken from the table the first time it
    is asked for. It stays a name of this module, which the functions here read when they
    run, so that a test can put another in its place (`tests/test_properties.py`); and the
    table is not read while the module loads, since every command that imports the gates
    would then parse it."""
    found = globals().get("REQUIRED")
    if found is None:
        found = globals()["REQUIRED"] = every_plan()
    return found


def __getattr__(name: str) -> Any:
    """`REQUIRED` (see `_required`), read when it is first named."""
    if name == "REQUIRED":
        return _required()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def not_asked(study_type: str | None) -> frozenset[str]:
    """The sections of the seven a design has no use for, which its plan is not asked for:
    a case report's analysis and deviations (the table's `not_asked`)."""
    return frozenset(study_types().get(study_type or "", {}).get("not_asked", ()))


def required_for(study_type: str | None) -> tuple[tuple[str, str, str], ...]:
    """The sections a plan for this design is asked for: the seven but those it sets aside,
    and the design's own, each with where it comes from in its hint."""
    if study_type is None or study_type not in study_types():
        return _required()
    aside = not_asked(study_type)
    own = tuple(
        (
            section["id"],
            section["heading"],
            say("{says} ({source})", says=section["says"], source=section["source"]),
        )
        for section in study_types()[study_type]["sections"]
    )
    return tuple(section for section in _required() if section[0] not in aside) + own


#: The sections no heading may name by its identifier. Every reader of the plan's Deviations
#: but the check of its sections finds it by its words (what it says since the first results,
#: the planned results it excuses, the controls, the registration, the brief), so one named
#: under other words was found by that check and read by none of the rest (round 1 of #824).
UNNAMED = frozenset({"deviations"})


def section_identifier(name: str) -> str:
    """The identifier that names a plan's section on a heading exactly, whatever the
    heading's words: the section's id with a hyphen for each space, `sampling` and
    `sample-size`, written `## Study sample {#sampling}`."""
    return name.replace(" ", "-")


def names_section(name: str, identifier: str | None) -> bool:
    """Whether a heading whose attribute block gives `identifier` (in lower case, as
    `heading_identifiers` reads it) names the section `name` exactly. None of `UNNAMED`."""
    return name not in UNNAMED and identifier == section_identifier(name)


def heading_identifiers(text: str, sections: list[Section]) -> list[str | None]:
    """The identifier each section's heading names, read from the heading's line of the
    plan, in lower case; None where it names none."""
    lines = text.split("\n")
    found = []
    for section in sections:
        line = lines[section.line - 1] if 0 < section.line <= len(lines) else ""
        named = heading_identifier(line)
        found.append(named.lower() if named else None)
    return found


def plan_path(project: Project) -> Path:
    return project.root / PLAN


def _read_plan(path: Path) -> tuple[str, Finding | None]:
    """The plan's text, and a warning if it had to be guessed at.

    A plan saved in Windows-1252 raised, and a gate that raises is `gate-errored`, which
    fails at every stage — from the one gate that is meant never to block. The headings
    are what this gate reads, and they survive a replaced accent; the warning is for
    everything else that will read the file. A byte-order mark is stripped, since in front
    of the first `#` it stops the title being a heading, and line endings are made `\\n`,
    since decoding bytes does not translate them and a setext underline followed by `\\r`
    is not an underline.

    A plan saved in UTF-16 is read as UTF-16, by its byte-order mark or, with none, by the
    order of its bytes that reads as text (`_utf16`), and is said not to be UTF-8: with no
    mark, its NULs decoded as UTF-8 and nothing was said, and none of its headings was read
    (Basile, 2026-12-14). A NUL in a plan otherwise UTF-8 is said, and read as nothing.
    """
    raw = path.read_bytes()

    def lines(text: str) -> str:
        return text.replace("\r\n", "\n").replace("\r", "\n")

    def warned(said: str) -> Finding:
        return Finding(
            gate=GATE,
            code="plan-not-utf8",
            severity=WARN,
            message=say("{plan} {said}", plan=PLAN.as_posix(), said=said),
            path=path,
            hint="re-save it as UTF-8; pandoc, git diffs and every other reader of the plan "
            "expect it",
        )

    order = _utf16(raw)
    if order:
        text = raw.decode(order, errors="replace").removeprefix("\ufeff")
        return lines(text), warned(say("is UTF-16, not UTF-8, so it was read as UTF-16"))
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        return lines(raw.decode("utf-8", errors="replace")), warned(
            say("is not UTF-8 (byte {byte}), so it was read with the undecodable characters "
                "replaced", byte=exc.start))  # fmt: skip
    if "\x00" in text:
        return lines(text.replace("\x00", "")), warned(
            say("holds a NUL (byte {byte}), which UTF-8 text does not, so it was read without "
                "it", byte=raw.index(0)))  # fmt: skip
    return lines(text), None


def _utf16(raw: bytes) -> str | None:
    """The codec a plan saved in UTF-16 is read with, or None where it is not: by its
    byte-order mark, or, with none, by the order that reads it as text, with no NUL and with
    a line break among it. A plan's line ends and the marks of its headings are ASCII, whose
    UTF-16 high byte is a NUL, so the order also has two NULs at least where its high bytes
    are, which one NUL in a UTF-8 text has not; where both orders read, the one whose high
    bytes hold more of the NULs. Not by how many of its characters have a NUL high byte,
    which a plan mostly of characters above U+00FF, in Japanese, has few of (round 1 of
    #1078)."""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "utf-16"
    if len(raw) < 4 or len(raw) % 2:
        return None
    high = {"utf-16-le": raw[1::2].count(0), "utf-16-be": raw[0::2].count(0)}
    fits = [order for order in high if high[order] >= 2 and _reads_as(raw, order)]
    if len(fits) == 2 and high["utf-16-le"] != high["utf-16-be"]:
        fits = [max(fits, key=high.__getitem__)]
    return fits[0] if len(fits) == 1 else None


def _reads_as(raw: bytes, order: str) -> bool:
    """Whether the bytes decode in this order of UTF-16 as text with lines: no NUL, and a
    line break."""
    try:
        text = raw.decode(order)
    except UnicodeDecodeError:
        return False
    return "\x00" not in text and ("\n" in text or "\r" in text)


#: The Unicode hyphens a heading may hold where its words have one: Word writes the
#: non-breaking hyphen (U+2011) where a line must not break there, and a plan pasted from
#: it keeps the character. Every reader of the plan's sections reads them as the hyphen its
#: patterns name (round 2 of #849).
_HYPHENS = str.maketrans({chr(0x2010): "-", chr(0x2011): "-"})


def _plan_sections(text: str) -> list[Section]:
    """The plan's sections, without the plan's own title.

    `# Analysis plan` is what `init` writes at the top, and it matched the "analysis"
    requirement — so the empty `## Analysis` scaffolded under it was never reported, and a
    plan with no Analysis section at all counted as having one. The first heading is the
    title when every heading after it is deeper, or when there is none: it encloses the plan
    rather than being a part of it. A plan that is one heading and some prose therefore has
    no sections, which is the truth about it.

    The text before the first heading is left out by its level, not its title. A heading
    that is only an attribute block, `### {#inclusion}`, has an empty title too, and was left
    out with what it heads.

    A heading's Unicode hyphens are the hyphen in its title (`_HYPHENS`).
    """
    sections = [replace(s, title=s.title.translate(_HYPHENS))
                for s in split_sections(text) if s.level > 0]  # fmt: skip
    if sections and all(s.level > sections[0].level for s in sections[1:]):
        return sections[1:]
    return sections


def _says_nothing(sections: list[Section], index: int) -> bool:
    """A heading with nothing under it, counting what its subsections say.

    Judged on the section's own text alone, a Population written entirely under
    `### Inclusion` was a heading with nothing under it; judged on everything it encloses,
    `### Inclusion` followed by `### Exclusion` would say something. So: every part of it
    is empty, headings aside.
    """
    return all(_EMPTY.match(part.body.strip()) for part in subsections(sections, index))


def deviations_said(text: str) -> str:
    """What a plan's Deviations section says, as words: its line breaks and spacing left
    out, so that a section re-wrapped says what it said. A block that declares controls or
    held-out data is left out: it declares, and says nothing of a deviation, and under the
    Deviations heading it would name there every key it declares (round 1 of #590)."""
    from manuscript_guard.gates.declarations import without_declarations

    pattern = dict((name, rule) for name, rule, _purpose in _required())["deviations"]
    sections = _plan_sections(without_declarations(text))
    said = [
        part.body
        for index, section in enumerate(sections)
        if re.search(pattern, section.title)
        for part in subsections(sections, index)
    ]
    return " ".join(" ".join(said).split())


def planned_results(text: str) -> list[Planned] | None:
    """The results a plan's Planned results section lists: for each list item under it, the
    first code span the item holds, where that is a key or a group of keys. None where the
    plan has no such section; an empty list where it has one and names no key in it.

    An item is read up to the next item or its first blank line, so a nested item's key is
    its own and not its parent's, and a key in prose after the list is no item's. An item
    whose first code span is not a key is not read: it is code."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    sections = _plan_sections(text)
    masked = mask(text)
    spans = code_spans(masked)
    items = list_items(text)
    lines = text.count("\n") + 2
    deviations = dict((name, rule) for name, rule, _purpose in _required())["deviations"]
    planned: list[Planned] | None = None
    for index, section in enumerate(sections):
        # "Changes to the planned results" heads the Deviations, not the list (round 1 of
        # #305): read as the list, it named no key and the plan was said to have none. The
        # words that come first say which: "Planned results and amendments" is the list
        # (round 1 of #351).
        named = re.search(PLANNED, section.title)
        changed = re.search(deviations, section.title)
        if not named or (changed and changed.start() < named.start()):
            continue
        planned = planned or []
        after = index + len(subsections(sections, index))
        end = sections[after].line if after < len(sections) else lines
        inside = [start for start in items if section.line < _line(text, start) < end]
        for number, start in enumerate(inside):
            stop = inside[number + 1] if number + 1 < len(inside) else _offset(text, end)
            blank = _BLANK_LINE.search(text, start, stop)
            stop = blank.start() if blank else stop
            first = next((span for span in spans if start <= span[0] < stop), None)
            if first is None:
                continue
            said = text[first[0] : first[1]].strip("`").strip()
            if group := _PLANNED_GROUP.fullmatch(said):
                planned.append(Planned(group.group(1), True, _line(text, start)))
            elif key := _PLANNED_KEY.fullmatch(said):
                named = next(part for part in key.groups() if part)
                planned.append(Planned(named, False, _line(text, start)))
    return planned


def _line(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _offset(text: str, line: int) -> int:
    """Where line `line` (from 1) starts, or the end of the text past its last line."""
    offset = 0
    for _ in range(line - 1):
        found = text.find("\n", offset)
        if found < 0:
            return len(text)
        offset = found + 1
    return offset


def _emitted(results: Results, planned: Planned) -> list[bool]:
    """Whether each result the planned key names is quoted: one entry for each value, table
    or model it names, none where the analysis emitted nothing under it."""
    key = planned.key
    kind, _, name = key.partition(".")
    if planned.group:
        # `table.*` and `model.*` name tables and models, which are not values (round 1 of
        # #305: the group was looked for among the values alone, and said to be missing).
        within = [v.quoted for k, v in results.values.items() if k.startswith(f"{key}.")]
        if kind == "table":
            within += [t.quoted for n, t in results.tables.items() if _under(n, name)]
        if kind == "model":
            within += [True for n in results.models if _under(n, name)]
        return within
    if key in results.values:
        return [results.values[key].quoted]
    if kind == "table" and name in results.tables:
        return [results.tables[name].quoted]
    if kind == "model" and name in results.models:
        return [True]
    return []


def _under(name: str, stem: str) -> bool:
    """Whether a table or model's name falls in a group: every one for `table.*`, those
    whose name opens with `adjusted.` for `model.adjusted.*`."""
    return not stem or name.startswith(f"{stem}.")


def _written(planned: Planned) -> str:
    """The key as a plan writes it: a key with no dot bound, since alone it is a word."""
    if planned.group:
        return f"{planned.key}.*"
    return planned.key if "." in planned.key else f"results.{planned.key}"


def _named(deviations: str, planned: Planned) -> bool:
    """Whether the Deviations section names the key, as the plan lists it or bound. A key
    with no dot only bound: `dose` is a word of the prose (round 2 of #305)."""
    key = re.escape(_written(planned))
    bound = r"(?:results\.)?" if planned.group or "." in planned.key else ""
    return bool(re.search(rf"(?<![\w.-]){bound}{key}(?![\w-]|\.\w)", deviations))


def _planned(text: str, path: Path, results: Results | None, stage: str | None) -> Report:
    """The results the plan promised against those the analysis emitted and quoted.

    Asked once the analysis is under way: at the design stage nothing has been emitted, and
    called without results nothing can be compared."""
    from manuscript_guard.policy import DESIGN

    planned = planned_results(text)
    if planned is None or results is None or stage in (None, DESIGN):
        return Report()
    if not planned:
        return Report(
            (
                Finding(
                    gate=GATE,
                    code="planned-results-unkeyed",
                    severity=WARN,
                    message="the plan's Planned results section names no result by its key",
                    path=path,
                    hint="list each result the paper will report as an item that opens with "
                    "its key in backticks, `ror.point`, or a group of keys, `ror.*`",
                ),
            ),
            {"planned_results": 0},
        )
    deviations = deviations_said(text)
    findings = []
    for item in planned:
        quoted = _emitted(results, item)
        if quoted and any(quoted):
            continue
        if _named(deviations, item):
            continue
        written = _written(item)
        findings.append(
            Finding(
                gate=GATE,
                code="planned-result-unquoted" if quoted else "planned-result-missing",
                severity=WARN,
                message=say(
                    "the plan lists {written} among the results the paper will report, and "
                    "the analysis emits it with quoted=False"
                    if quoted
                    else "the plan lists {written} among the results the paper will report, and "
                    "the analysis emits nothing under it",
                    written=written,
                ),  # fmt: skip
                path=path,
                line=item.line,
                hint=say(
                    "report it, or say under Deviations from the plan why it is not "
                    "reported, naming {written}",
                    written=written,
                ),
            )
        )
    return Report(tuple(findings), {"planned_results": len(planned)})


def _declared(text: str, path: Path, stage: str | None) -> Report:
    """Each control or held-out entry of the plan's YAML blocks that does not say what the
    form asks, at its line: a warning, and a failure at submission, since what it declares
    is then checked by nothing (DESIGN.md, "Controls the plan declares")."""
    from manuscript_guard.gates.declarations import read_declarations
    from manuscript_guard.policy import SUBMISSION

    declarations = read_declarations(text)
    findings = tuple(
        Finding(
            gate=GATE,
            code="plan-declarations-unreadable",
            severity=FAIL if stage == SUBMISSION else WARN,
            message=say("the plan's declaration is not read: {problem}",
                        problem=ours(problem.message)),
            path=path,
            line=problem.line,
            hint="write each control with its key, kind, of, expected and rule, and its null "
            "with holds-expected or within, and each held-out input with its input and "
            "validated_by, in a ```yaml block; the analysis-plan skill has the form",
        )
        for problem in declarations.unreadable
    )
    if not declarations.declared:
        return Report(findings)
    counts = {"controls_declared": len(declarations.controls),
              "held_out_declared": len(declarations.held_out)}  # fmt: skip
    return Report(findings, counts)


def _results_freeze(folder: Path) -> bool:
    """Whether a results file of `folder` is one the emitters freeze the plan on writing. One
    that does not read is taken for one: what it holds is not known."""
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else ():
        try:
            document = read_structured(path)
        except ContractError:
            return True
        if not isinstance(document, dict) or not counts_only(document):
            return True
    return False


_NOT_KEPT = ("the emitter does not keep a plan that holds a NUL or is not UTF-8 text, as "
             "one saved in UTF-16 is: save it as UTF-8, and run the analysis again with the "
             "results folder emptied; a write with results already there keeps it as having "
             "come late")  # fmt: skip


def _unkeepable(plan: Path) -> bool:
    """Whether the emitters would not keep this plan (`emit.freeze_plan`): it does not
    decode as UTF-8, or holds a NUL."""
    try:
        return "\x00" in plan.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError:
        return True
    except OSError:
        return False


def _frozen(project: Project, path: Path, text: str) -> Report:
    """The plan against the copy kept when the first results were written."""
    frozen = project.root / FROZEN_PLAN
    if not frozen.is_file():
        if _results_freeze(project.path("results")):
            return Report(
                (
                    Finding(
                        gate=GATE,
                        code="plan-not-frozen",
                        severity=INFO,
                        message=say(
                            "results exist and no {frozen_plan} records the plan as it stood "
                            "when they were first written",
                            frozen_plan=FROZEN_PLAN.as_posix(),
                        ),
                        path=path,
                        hint=_NOT_KEPT if _unkeepable(path) else
                        "the emitter keeps it on the next write of a result, as having come "
                        "late while results are already there; a plan changed before then "
                        "cannot be told from one written first",
                    ),
                )
            )
        return Report()
    try:
        record = read_structured(frozen)
    except ContractError:
        record = None
    if not isinstance(record, dict) or not isinstance(record.get("plan"), str) or not \
            isinstance(record.get("sha256"), str):  # fmt: skip
        return Report(
            (
                Finding(
                    gate=GATE,
                    code="plan-frozen-unreadable",
                    severity=WARN,
                    message=say(
                        "{frozen_plan} does not hold the plan and its digest",
                        frozen_plan=FROZEN_PLAN.as_posix(),
                    ),
                    path=frozen,
                    hint="it is written by the emitter, never by hand; restore it from version "
                    "control",
                ),
            )
        )
    late = _kept_late(record, frozen)
    # Unchanged by its bytes, or by its words: a plan re-wrapped says what it said. A copy
    # kept with a byte-order mark, before the emitters took it off, is read without it.
    kept = record["plan"].removeprefix("\ufeff")
    if source_digest_matches(path, record["sha256"]) or text.split() == kept.split():
        return late
    if new_deviation(text, kept):
        return late
    return late.with_findings(
        Finding(
            gate=GATE,
            code="plan-changed-after-results",
            severity=WARN,
            message=say(
                "the plan has changed since the first results were written ({day}), and its "
                "Deviations section has no entry it did not have then",
                day=_kept_on(record),
            ),
            path=path,
            hint="add an entry under Deviations, as a paragraph or a bulleted or numbered "
            "item of its own, that says what changed, when, who decided, and whether the "
            "results it affects were known by then; a word or a date changed in an entry "
            "already there does not say it, nor does a row added to a table or an item to a "
            "list marked by letters, which are one entry each",
        )
    )


def _kept_on(record: dict) -> str:
    """When the copy says it was kept, as the copy writes it."""
    return str(record["frozen_at"]) if "frozen_at" in record else say("date not recorded")


def _kept_late(record: dict, frozen: Path) -> Report:
    """A warning where the copy says it was kept when results were already written
    (`emit.freeze_plan`'s `late`): a plan written after a first run, or kept again after its
    copy was deleted, which nothing can now tell from one written first (Basile,
    2026-12-14)."""
    if record.get("late") is not True:
        return Report()
    return Report(
        (
            Finding(
                gate=GATE,
                code="plan-frozen-late",
                severity=WARN,
                message=say(
                    "{frozen_plan} kept the plan ({day}) when results were already written, so "
                    "whether it was written before them cannot be told",
                    frozen_plan=FROZEN_PLAN.as_posix(),
                    day=_kept_on(record),
                ),
                path=frozen,
                hint="only a copy kept before the results clears it: where one is in version "
                "control, restore it; otherwise the warning stays, and the Methods say when "
                "the plan was written and which results were known by then",
            ),
        )
    )


#: A line that may open an item of a list: a bullet, or a number and its stop, "1." or
#: "1)". Not a letter or a roman numeral: a list marked so is one entry, as a table is, and a
#: line wrapped at an initial or an abbreviation, "A. Jones", "p. 12", stays in its entry
#: (Basile, 2026-12-14; the fix-only round of #1078).
_ITEM = re.compile(r"^[ \t]*(?:[-*+]|(\d{1,9})[.)])(?:[ \t]+|$)")


def deviation_entries(text: str) -> list[str]:
    """The entries of a plan's Deviations section, each as its words: each paragraph, and
    each item of a list, without its bullet or number, so that an entry re-wrapped or
    renumbered is the entry it was. A block that declares controls or held-out data is left
    out, as `deviations_said` leaves it."""
    from manuscript_guard.gates.declarations import without_declarations

    pattern = dict((name, rule) for name, rule, _purpose in _required())["deviations"]
    sections = _plan_sections(without_declarations(text))
    read: set[int] = set()
    entries: list[str] = []
    for index, section in enumerate(sections):
        if not re.search(pattern, section.title):
            continue
        for part in subsections(sections, index):
            if part.line not in read:
                read.add(part.line)
                entries += _entries(part.body)
    return entries


def _entries(body: str) -> list[str]:
    """The entries of a body: each paragraph, and each item of a list marked by a bullet or a
    number. A table, or a list marked by letters or roman numerals, is one entry, so a row or
    an item added to it is an edit of that entry (Basile, 2026-12-14; the fix-only round of
    #1078)."""
    found: list[str] = []
    for block in re.split(r"\n[ \t]*\n", body):
        current: list[str] = []
        number: int | None = None
        fresh = True
        for line in block.split("\n"):
            item = _ITEM.match(line)
            if item and _opens(item, fresh, number):
                found.append(" ".join(current))
                current = []
                number = int(item[1]) if item[1] else None
            else:
                item = None
            current += (line[item.end():] if item else line).split()
            fresh = fresh and not line.strip()
        found.append(" ".join(current))
    return [entry for entry in found if entry]


def _opens(item: re.Match[str], fresh: bool, number: int | None) -> bool:
    """Whether a line that looks like an item opens one: a bullet always; a number at the
    start of a paragraph, at 1 (where CommonMark lets a list break into a paragraph), or one
    after the number of the item being read. Elsewhere it is a line wrapped at a year or a
    count, "in November\n2026. The", and the entry goes on."""
    if item[1] is None:
        return True
    said = int(item[1])
    return fresh or said == 1 or (number is not None and said == number + 1)


def _words(entry: str) -> tuple[str, ...]:
    """An entry's words in lower case, each without the punctuation at its ends, so that
    "far." and "far," are one word and a table's pipes and rules are none (round 1 of
    #1078)."""
    stripped = (re.sub(r"^\W+|\W+$", "", word).casefold() for word in entry.split())
    return tuple(word for word in stripped if word)


def new_deviation(text: str, kept: str) -> bool:
    """Whether the plan's Deviations hold an entry the kept copy's do not (Basile,
    2026-12-14): one that is no entry of the kept copy, wherever it stands, and not one of
    the kept entries that is gone, edited. Entries are compared by their words (`_words`),
    and an entry is an edit of another where at least half of the words of the two are the
    same, in order (`difflib`'s ratio): a word or a date changed, added or taken out. Each
    entry gone is the edit of one entry at most, so that an entry edited beside a new one of
    the same form leaves the new one new (round 1 of #1078). Before, any change to the
    section said it."""
    from collections import Counter

    left = Counter(words for words in map(_words, deviation_entries(kept)) if words)
    added = []
    for words in filter(None, map(_words, deviation_entries(text))):
        if left[words]:
            left[words] -= 1
        else:
            added.append(words)
    gone = list(left.elements())
    return _edits(gone, added) < len(added)


def _edits(gone: list[tuple[str, ...]], added: list[tuple[str, ...]]) -> int:
    """How many of the entries added are edits of the entries gone, each gone entry the edit
    of one at most: the largest matching of the two, of the pairs at a ratio of a half or
    more (Kuhn's augmenting paths; a section holds few entries)."""
    import difflib

    near = [[j for j, new in enumerate(added)
             if difflib.SequenceMatcher(None, old, new, autojunk=False).ratio() >= 0.5]
            for old in gone]  # fmt: skip
    edited: dict[int, int] = {}

    def matched(i: int, seen: set[int]) -> bool:
        for j in near[i]:
            if j not in seen:
                seen.add(j)
                if j not in edited or matched(edited[j], seen):
                    edited[j] = i
                    return True
        return False

    return sum(matched(i, set()) for i in range(len(gone)))


def check_design(
    project: Project, results: Results | None = None, stage: str | None = None
) -> Report:
    """The plan's sections, and, while it is being written, whether the data were looked at;
    and the data dictionary, where there is one.

    `results` and `stage` are what `check` has; called without them, the feasibility
    results are not asked for. A dictionary that cannot be read or breaks its schema is said
    here once (`dictionary-invalid`), for every reader of it: the data-quality checks read
    the same file and say nothing of its shape."""
    dictionary, read = load_dictionary(project)
    report = _check_plan(project, results, stage).merge(read)
    if dictionary is None:
        return report
    from manuscript_guard.gates.collection import check_collection

    path = plan_path(project)
    text = _read_plan(path)[0] if path.is_file() else None
    return report.merge(check_collection(path, text, dictionary, _checklists(project, dictionary)))


def _checklists(project: Project, dictionary) -> dict[str, set[str] | None]:
    """For each guideline a dictionary entry names, the item ids of the checklist the project
    reads for it, or None where it has none it can read."""
    from manuscript_guard.gates.reporting import checklist_path

    found: dict[str, set[str] | None] = {}
    for guideline in {name for v in dictionary.variables for name, _items in v.reporting}:
        path = checklist_path(project, guideline)
        try:
            document = read_structured(path) if path is not None else None
        except ContractError:
            document = None
        items = document.get("items") if isinstance(document, dict) else None
        found[guideline] = (
            {str(item["id"]) for item in items if isinstance(item, dict) and "id" in item}
            if isinstance(items, list) else None
        )  # fmt: skip
    return found


def _check_plan(project: Project, results: Results | None, stage: str | None) -> Report:
    path = plan_path(project)
    analysis = analysis_digests(project)

    if not path.exists():
        if not analysis:
            return Report(counts={"design_sections": 0})
        return Report(
            (
                Finding(
                    gate=GATE,
                    code="no-analysis-plan",
                    severity=WARN,
                    message=say(
                        "{count} analysis file(s) exist and there is no {plan}",
                        count=len(analysis),
                        plan=PLAN,
                    ),
                    path=path,
                    hint="write down what you intended before you did it; the analysis-plan "
                    "skill has the outline. A deviation that was declared is a decision",
                )
            ,),
            {"design_sections": 0},
        )

    text, unreadable = _read_plan(path)
    sections = _plan_sections(text)
    report = Report((unreadable,)) if unreadable else Report()
    report = report.merge(_frozen(project, path, text))
    report = report.merge(_planned(text, path, results, stage))
    report = report.merge(_declared(text, path, stage))
    covered = 0
    said: set[str] = set()

    required = required_for(project.study_type)
    # A heading is its section's by its words, or exactly by the identifier it names, which
    # answers a false alarm of the words (DESIGN.md, Known gaps, "A design's sections are
    # found by the words of their headings").
    named = heading_identifiers(text, sections)
    for name, pattern, purpose in required:
        matching = [i for i, s in enumerate(sections)
                    if names_section(name, named[i]) or re.search(pattern, s.title)]  # fmt: skip
        if not matching:
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="plan-section-missing",
                    severity=WARN,
                    message=say("the plan says nothing about {name}", name=name),
                    path=path,
                    hint=ours(purpose) if name in UNNAMED else say(
                        "{purpose}; where a heading of the plan says it in other words, name "
                        "the section on that heading: {{#{identifier}}}",
                        purpose=purpose,
                        identifier=section_identifier(name),
                    ),
                )
            )
            continue
        if all(_says_nothing(sections, i) for i in matching):
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="plan-section-empty",
                    severity=WARN,
                    message=say(
                        "the plan's {name} section is a heading with nothing under it", name=name
                    ),
                    path=path,
                    line=sections[matching[0]].line,
                    hint=ours(purpose),
                )
            )
            continue
        covered += 1
        said.add(name)

    if covered == len(required):
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="plan-complete",
                severity=INFO,
                message=say(
                    "analysis plan covers all {covered} expected sections", covered=covered
                ),
                path=path,
            )
        )

    if "analysis" in said and _feasibility_unknown(results, stage):
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="feasibility-not-run",
                severity=WARN,
                message=say(
                    "the plan sets out an analysis, and no result says what the data can "
                    "answer: nothing is emitted under {feasibility} or {quality}",
                    feasibility=FEASIBILITY,
                    quality=QUALITY,
                ),
                path=path,
                hint=say(
                    "write a feasibility script, analysis/00_feasibility.py or .R, that emits "
                    "the cohort at each selection step, the outcome's events, each planned "
                    "variable's missing values, the date range and the duplicates found, as "
                    "{feasibility}<name>, or hand the data to check_data against the data "
                    "dictionary; a key outside {feasibility} and {quality}, a table or a model "
                    "would freeze the plan; the analysis-plan skill has the outline",
                    feasibility=FEASIBILITY,
                    quality=QUALITY,
                ),
            )
        )

    return report.with_counts(design_sections=covered, design_expected=len(required))


def _feasibility_unknown(results: Results | None, stage: str | None) -> bool:
    """While the plan is being written, whether no result says what the data can answer.

    Asked at the design stage only, whatever has been emitted: from the analysis stage on,
    the analysis's own results say it.
    """
    from manuscript_guard.policy import DESIGN

    if results is None or stage != DESIGN:
        return False
    return not any(key.startswith((FEASIBILITY, QUALITY)) for key in results.values)
