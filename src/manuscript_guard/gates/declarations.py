"""What the plan declares in a YAML block: its controls, and its held-out data.

A control shows that the analysis can find an answer: data simulated with a known effect, a
positive control (an association known to exist) or a negative control (an exposure or an
outcome where no effect is expected), each put through the analysis that gives the result
it stands beside. A held-out input is data kept from the model's development, read only by
the script that validates the model on it. Both are declared in `design/plan.md`, before the
first results, so that the frozen copy of the plan shows what was chosen before they were
known (DESIGN.md, "Controls the plan declares, and data held out until the model is fixed").

They are written in a fenced block whose language is `yaml`, anywhere in the plan, under
`controls:` and `held_out:`. A block with neither key is the author's and is not read. The
block is found as pandoc finds a fenced block (`text.fences.fenced_spans`), after the front
matter and outside HTML comments, which pandoc drops; it is read with PyYAML's safe loader,
as `paper.yaml` is, and a key YAML would read twice is said, since YAML keeps the second
and says nothing. Each entry that breaks the form below is said at its line and left out;
the others are read.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

import yaml

from manuscript_guard.said import say

if TYPE_CHECKING:
    from manuscript_guard.contracts.project import Project

#: The kinds of control (D5.1).
KINDS = ("simulated", "positive", "negative")
#: The rules that pass a control (D5.2): the interval holds the expected value; the interval
#: holds the null, which the expected value then is; the estimate is within a distance of it.
HOLDS_EXPECTED, HOLDS_NULL, WITHIN = "holds-expected", "holds-null", "within"
RULES = (HOLDS_EXPECTED, HOLDS_NULL, WITHIN)
#: The nulls a `holds-null` control may expect: of a difference and of a ratio.
NULLS = (0, 1)

#: A key as the emitter takes one (`results.schema.json`, `values`).
_KEY = re.compile(r"[a-z][a-z0-9_]*(?:\.[a-z0-9_]+)*")
#: The result a control stands beside, as Planned results write a key: as emitted, bound
#: (`results.dose`), or a group (`ror.*`, `results.ror.*`).
_OF = re.compile(r"(?:results\.)?([a-z][a-z0-9_]*(?:\.[a-z0-9_]+)*)(\.\*)?")

_CONTROL_KEYS = {"key", "kind", "of", "expected", "rule", "distance", "null"}
_CONTROL_NEEDS = ("key", "kind", "of", "expected", "rule")
_HELD_OUT_KEYS = {"input", "validated_by", "model", "read_by"}
_HELD_OUT_NEEDS = ("input", "validated_by")
_SECTIONS = ("controls", "held_out")
#: The languages a block that declares is fenced as: `yaml`, and `yml`, which is the same
#: and which a block typed with it would otherwise be passed over in silence (round 1).
_YAML = frozenset({"yaml", "yml"})
#: What building a field's value may raise: the safe loader's constructors raise a
#: ConstructorError, a ValueError, a KeyError (`!!bool maybe`), an AttributeError
#: (`!!timestamp soon`), an IndexError (`!!int ''`) or an OverflowError, by the tag and the
#: value, so any of them is a value that does not read (round 2 of #599).
_UNBUILT: tuple[type[Exception], ...] = (Exception,)
#: A line that opens with either key: what says a block that is not YAML meant to declare.
_DECLARING = re.compile(r"(?m)^[ \t]*[\"']?(?:controls|held_out)[\"']?[ \t]*:")


@dataclass(frozen=True)
class Control:
    """A control the plan declares, at the line its entry opens on."""

    key: str
    kind: str
    of: str  # the key, or the stem of a group, without `results.`
    group: bool
    expected: float
    rule: str
    distance: float | None
    line: int
    #: The null its interval is to leave out where it expects an effect, its expected value
    #: being another; None for `holds-null`, whose expected value is its null (Basile,
    #: 2026-11-09, round 1 of PR 3).
    null: float | None = None

    def said(self) -> tuple:
        """What the control is, without where it is written: what a frozen copy is held to."""
        return (self.kind, self.of, self.group, self.expected, self.rule, self.distance,
                self.null)  # fmt: skip


@dataclass(frozen=True)
class HeldOut:
    """A held-out input, the script that validates on it, and the model's files, if any."""

    input: str
    validated_by: str
    model: tuple[str, ...]
    read_by: tuple[str, ...]
    line: int

    def said(self) -> tuple:
        return (self.validated_by, self.model, self.read_by)

    def readers(self) -> tuple[str, ...]:
        """The scripts the plan lets read the input: the validator, and the others named."""
        return (self.validated_by, *self.read_by)


@dataclass(frozen=True)
class Unreadable:
    """An entry or a block that does not say what the form asks, at its line."""

    line: int
    message: str


@dataclass(frozen=True)
class Declarations:
    controls: tuple[Control, ...] = ()
    held_out: tuple[HeldOut, ...] = ()
    unreadable: tuple[Unreadable, ...] = ()
    #: Whether any block holds `controls` or `held_out`, read or not.
    declared: bool = False
    #: The key of each control entry refused, where it gives one: declared, if not read, so
    #: that no other finding says the plan declares no such control (round 1 of PR 2a).
    refused_keys: tuple[str, ...] = ()


@dataclass(frozen=True)
class _Block:
    start: int  # where the fence opens, in the text with its line ends made LF
    end: int  # just past the block
    first: int  # the line its body starts on
    root: yaml.MappingNode | None  # its YAML, where it is YAML
    error: Unreadable | None  # why it is not, where it is not and seems to declare


def _lf(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _blocks(text: str) -> list[_Block]:
    """Each fenced `yaml` block that declares controls or held-out data: one whose mapping
    holds either key, or one that is not YAML and has a line opening with either."""
    from manuscript_guard.text.fences import fenced_spans
    from manuscript_guard.text.masking import fenced_blocks, front_matter_end, html_comments

    comments = html_comments(text, fenced_blocks(text))
    found = []
    for fence in fenced_spans(text, front_matter_end(text)):
        if fence.language not in _YAML or any(a <= fence.start < b for a, b in comments):
            continue
        first = text.count("\n", 0, fence.body_start) + 1
        body = text[fence.body_start : fence.body_end]
        try:
            root = yaml.compose(body, Loader=yaml.SafeLoader)
        except yaml.YAMLError as exc:
            if _DECLARING.search(body):
                mark = getattr(exc, "problem_mark", None)
                at = first + (mark.line if mark is not None else 0)
                error = Unreadable(
                    at, say("the block is not YAML: {problem}", problem=_problem(exc))
                )
                found.append(_Block(fence.start, fence.end, first, None, error))
            continue
        if isinstance(root, yaml.MappingNode) and any(
            isinstance(name, yaml.ScalarNode) and name.value in _SECTIONS
            for name, _value in root.value
        ):
            found.append(_Block(fence.start, fence.end, first, root, None))
    return found


def without_declarations(text: str) -> str:
    """The text with each block that declares controls or held-out data blanked, its line
    ends kept. What the Deviations say is read from this: a block declares and says nothing
    of a deviation, and one under the Deviations heading would otherwise name there every
    key it declares (round 1 of #590)."""
    text = _lf(text)
    for block in reversed(_blocks(text)):
        gap = text[block.start : block.end]
        text = text[: block.start] + "\n" * gap.count("\n") + text[block.end :]
    return text


def frozen_plan(project: Project) -> tuple[str | None, bool]:
    """The plan's text as its frozen copy keeps it, and whether the copy marks an
    all-synthetic first run: None where there is no copy that reads (G12 says why). What a
    control or a held-out input declared before the first results is read from."""
    from manuscript_guard.contracts._schema import ContractError, read_structured
    from manuscript_guard.emit import FROZEN_PLAN

    frozen = project.root / FROZEN_PLAN
    if not frozen.is_file():
        return None, False
    try:
        record = read_structured(frozen)
    except ContractError:
        return None, False
    if not isinstance(record, dict) or not isinstance(record.get("plan"), str):
        return None, False
    return record["plan"].removeprefix("﻿"), record.get("synthetic") is True


def read_declarations(text: str, *, null_asked: bool = True) -> Declarations:
    """The controls and the held-out inputs the plan's YAML blocks declare. Without
    `null_asked`, a control held to its expected value may give no `null`, as a frozen copy
    written before one was asked for does (round 1 of PR 2c); one it gives is still read."""
    text = _lf(text)
    controls: list[Control] = []
    held_out: list[HeldOut] = []
    unreadable: list[Unreadable] = []
    refused: list[str] = []
    seen: dict[str, tuple[int, int]] = {}
    blocks = _blocks(text)
    for number, block in enumerate(blocks):
        if block.root is None:
            unreadable.append(block.error or Unreadable(block.first, say("the block is not YAML")))
            continue
        first = block.first
        sections = [(name, value) for name, value in block.root.value
                    if isinstance(name, yaml.ScalarNode) and name.value in _SECTIONS]  # fmt: skip
        for name, value in sections:
            at = first + name.start_mark.line
            if name.value in seen:
                before, where = seen[name.value]
                said = say("{section} is given twice in the block, at line {line} too; the "
                           "first is read and this one is not" if where == number else
                           "{section} is declared in another block too, at line {line}; one "
                           "block holds each", section=name.value, line=before)  # fmt: skip
                unreadable.append(Unreadable(at, said))
                continue
            if not isinstance(value, yaml.SequenceNode):
                unreadable.append(
                    Unreadable(at, say("{section} is not a list of entries", section=name.value))
                )
                continue
            # Only a section that is read is the first: one refused leaves the next to be read.
            seen[name.value] = (at, number)
            for item in value.value:
                line = first + item.start_mark.line
                read = (_control(item, line, null_asked) if name.value == "controls"
                        else _held_out(item, line))  # fmt: skip
                if isinstance(read, Unreadable):
                    unreadable.append(read)
                    if name.value == "controls" and (given := _key_of(item)) is not None:
                        refused.append(given)
                elif isinstance(read, Control):
                    controls.append(read)
                else:
                    held_out.append(read)
    controls, held_out, twice = _once(controls, held_out)
    refused += [problem.message.split()[2] for problem in twice
                if problem.message.startswith("the control ")]  # fmt: skip
    return Declarations(tuple(controls), tuple(held_out), tuple(unreadable + twice),
                        bool(blocks), tuple(refused))  # fmt: skip


def _key_of(node: yaml.Node) -> str | None:
    """The `key` a control entry gives as plain text, read or not."""
    if not isinstance(node, yaml.MappingNode):
        return None
    for name, value in node.value:
        if isinstance(name, yaml.ScalarNode) and name.value == "key" and \
                isinstance(value, yaml.ScalarNode):  # fmt: skip
            return value.value
    return None


def _problem(exc: yaml.YAMLError) -> str:
    problem = getattr(exc, "problem", None) or str(exc).splitlines()[0]
    return str(problem)


def _fields(
    node: yaml.Node, line: int, known: set[str], needs: tuple[str, ...], what: str
) -> dict[str, object] | Unreadable:
    """The entry's fields as values, or what is wrong with it. `line` is the entry's."""
    if not isinstance(node, yaml.MappingNode):
        return Unreadable(line, say("each entry is a mapping of {fields}", fields=needs))
    fields: dict[str, object] = {}
    for name, value in node.value:
        said = name.value if isinstance(name, yaml.ScalarNode) else None
        at = line + name.start_mark.line - node.start_mark.line
        if said not in known:
            return Unreadable(at, say("{field} is not a field of the {what}: one of {fields}",
                                      field=repr(said), what=what,
                                      fields=sorted(known)))  # fmt: skip
        if said in fields:
            return Unreadable(at, say("{field} is given twice; YAML reads the second and "
                                      "drops the first", field=said))  # fmt: skip
        try:
            fields[said] = _value(value)
        except _UNBUILT as exc:
            # A tag the safe loader has none for, a value its tag refuses, a date that is no
            # day: said, where raised it stopped G12 whole (rounds 1 and 2 of #599).
            shown = str(exc).splitlines()[0] if isinstance(exc, yaml.YAMLError) else say(
                "{tag} does not take {value}", tag=value.tag,
                value=repr(getattr(value, "value", "")))  # fmt: skip
            return Unreadable(at, say("{field} is not a value YAML can read: {why}",
                                      field=said, why=shown))  # fmt: skip
    missing = [need for need in needs if need not in fields]
    if missing:
        return Unreadable(line, say("the {what} gives no {missing}", what=what,
                                    missing=_and_no(missing)))  # fmt: skip
    return fields


def _and_no(missing: list[str]) -> str:
    """The fields an entry does not give, as said after "gives no"."""
    first, *rest = missing
    return say("{first} and no {rest}", first=first, rest=_and_no(rest)) if rest else first


def _value(node: yaml.Node) -> object:
    """A node's value, as the safe loader builds it."""
    loader = yaml.SafeLoader("")
    try:
        return loader.construct_object(node, deep=True)
    finally:
        loader.dispose()


def _number(value: object) -> bool:
    """A finite number that is not true or false; an integer too large for a float is none."""
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(float(value))
    except OverflowError:
        return False


def _control(node: yaml.Node, line: int, null_asked: bool = True) -> Control | Unreadable:
    fields = _fields(node, line, _CONTROL_KEYS, _CONTROL_NEEDS, say("control"))
    if isinstance(fields, Unreadable):
        return fields
    key, kind, of, rule = fields["key"], fields["kind"], fields["of"], fields["rule"]
    expected, distance = fields["expected"], fields.get("distance")
    if not isinstance(key, str) or not _KEY.fullmatch(key):
        return Unreadable(line, say("the control's key {key} is not one the emitter takes: "
                                    "lower case, digits and underscores, joined by dots",
                                    key=repr(key)))  # fmt: skip
    if kind not in KINDS:
        return Unreadable(line, say("{key}: its kind {kind} is none of {kinds}", key=key,
                                    kind=repr(kind), kinds=KINDS))  # fmt: skip
    written = _OF.fullmatch(of) if isinstance(of, str) else None
    if written is None:
        return Unreadable(line, say("{key}: of {of} names no result: a key, `ror.point`, or "
                                    "a group, `ror.*`", key=key, of=repr(of)))  # fmt: skip
    if _own(key, written.group(1), bool(written.group(2))):
        return Unreadable(line, say("{key}: its values fall under the result it stands "
                                    "beside, {of}, so it would stand beside itself", key=key,
                                    of=of))  # fmt: skip
    if not _number(expected):
        return Unreadable(line, say("{key}: the expected value {expected} is not a number "
                                    "(YAML reads 1e-3 as words; write 0.001)", key=key,
                                    expected=repr(expected)))  # fmt: skip
    if rule not in RULES:
        return Unreadable(line, say("{key}: its rule {rule} is none of {rules}", key=key,
                                    rule=repr(rule), rules=RULES))  # fmt: skip
    if rule == WITHIN:
        if distance is None or not _number(distance) or distance <= 0:
            return Unreadable(line, say("{key}: a control passed within a distance gives "
                                        "that distance, a number above nought",
                                        key=key))  # fmt: skip
    elif distance is not None:
        return Unreadable(line, say("{key}: a distance is given only with the rule {rule}",
                                    key=key, rule=WITHIN))  # fmt: skip
    if rule == HOLDS_NULL and expected not in NULLS:
        return Unreadable(line, say("{key}: a control that holds the null expects the null, "
                                    "0 or 1, not {expected}", key=key,
                                    expected=repr(expected)))  # fmt: skip
    null = fields.get("null")
    if (null_asked or null is not None) and (problem := _null_refused(key, rule, null)):
        return Unreadable(line, problem)
    return Control(key, kind, written.group(1), bool(written.group(2)), float(expected), rule,
                   None if distance is None else float(distance), line,
                   None if null is None else float(null))  # fmt: skip


def _null_refused(key: str, rule: str, null: object) -> str | None:
    """Why a control's `null` does not read, or None. A control held to its expected value
    names the null its interval is to leave out where it expects an effect, 0 or 1; one that
    holds the null has its expected value for its null, and gives none (Basile, 2026-11-09,
    round 1 of PR 3)."""
    if rule == HOLDS_NULL:
        return None if null is None else say(
            "{key}: a control that holds the null has its expected value for its null, and "
            "gives no `null`", key=key)  # fmt: skip
    if _number(null) and null in NULLS:
        return None
    return say("{key}: a control held to its expected value names the null its interval is to "
               "leave out where it expects an effect: `null: 1` for a ratio, `null: 0` for a "
               "difference", key=key)  # fmt: skip


#: What a control publishes under its key, as `Emitter.interval` names an estimate's parts.
PARTS = ("point", "ci_low", "ci_high")


def _own(key: str, of: str, group: bool) -> bool:
    """Whether a control's values fall under the result it names, or that result under the
    control: `ror.shuffled` of `ror.*`, `ror` of `ror.*` (its `ror.point` is under it), or
    `ror` of `ror.point`. It would then stand beside its own values (round 3 of #590)."""
    values = [f"{key}.{part}" for part in PARTS]
    if group:
        return any(value.startswith(f"{of}.") for value in values) or of.startswith(f"{key}.") \
            or of == key  # fmt: skip
    return of in values or of == key or of.startswith(f"{key}.")


def _path(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip()) and value == value.strip()


def _held_out(node: yaml.Node, line: int) -> HeldOut | Unreadable:
    fields = _fields(node, line, _HELD_OUT_KEYS, _HELD_OUT_NEEDS, say("held-out input"))
    if isinstance(fields, Unreadable):
        return fields
    given, script = fields["input"], fields["validated_by"]
    if not _path(given):
        return Unreadable(line, say("the held-out input {input} is not a path",
                                    input=repr(given)))  # fmt: skip
    if not _path(script):
        return Unreadable(line, say("{input}: validated_by {script} is not a script's path",
                                    input=given, script=repr(script)))  # fmt: skip
    paths: dict[str, tuple[str, ...]] = {}
    for name in ("model", "read_by"):
        written = fields.get(name, [])
        listed = [written] if isinstance(written, str) else written
        if not isinstance(listed, list) or not all(_path(m) for m in listed):
            return Unreadable(line, say("{input}: {field} {written} is not a path or a list "
                                        "of paths", input=given, field=name,
                                        written=repr(written)))  # fmt: skip
        paths[name] = tuple(_posix(m) for m in listed)
    return HeldOut(_posix(given), _posix(script), paths["model"], paths["read_by"], line)


def _posix(path: str) -> str:
    """A path as the emitters record one: with forward slashes, from the project's root, `.`
    and `..` collapsed as text, so `data/./v.csv` is `data/v.csv` (round 1 of PR 2b)."""
    import posixpath

    return posixpath.normpath(path.replace("\\", "/"))


def _once(
    controls: list[Control], held_out: list[HeldOut]
) -> tuple[list[Control], list[HeldOut], list[Unreadable]]:
    """Each key and each input once: one declared twice is said at the second, and neither is
    read, since which was meant cannot be told."""
    twice: list[Unreadable] = []
    keys = [c.key for c in controls]
    inputs = [h.input for h in held_out]
    for entries, of in ((controls, keys), (held_out, inputs)):
        for index, entry in enumerate(entries):
            said = of[index]
            if of.index(said) != index:
                twice.append(Unreadable(entry.line, say(
                    "the control {named} is declared twice" if of is keys else
                    "the held-out input {named} is declared twice", named=said)))  # fmt: skip
    controls = [c for c in controls if keys.count(c.key) == 1]
    held_out = [h for h in held_out if inputs.count(h.input) == 1]
    return controls, held_out, twice
