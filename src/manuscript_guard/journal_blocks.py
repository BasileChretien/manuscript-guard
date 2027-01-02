"""The rules a journal gives for what stands beside the paper's text: the boxes printed beside the
abstract, the graphical abstract, and the files of the figures. Which there are, how a person types
the value of one, and how it is said.

Each is a rule of `journal_rules.ASKED`, confirmed, said not to be there and taken out like any
other. Two things set them apart.

A box is one rule with one quote and many values, so its value is typed a field at a time,
`items_max=5`, by the names the profile has, and so is the resolution of each kind of figure. A
field that is not typed stays as it is, and one typed with nothing after its sign is taken out.

There are thirty of them, and most journals state few. So a person may say of a whole block that
the pages have no such rule, `--no-rule figures`, and `journal` counts the open ones by block.

The values are read by the profile's own schema, so that what it takes is said in one place.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from manuscript_guard.contracts._schema import load_schema
from manuscript_guard.gates.journal_quotes import PAGE_KEYS

BOXES, GRAPHICAL, ARTWORK = "boxes", "graphical_abstract", "figures"
#: Each box that is asked about, with the heading it usually stands under. A profile may hold one of
#: another name, which is filled in the file as a statement of another name is.
BOX_HEADINGS = {
    "highlights": "^highlights$",
    "key-points": "^key points$",
    "research-in-context": "^research in context$",
    "plain-language-summary": "^plain[- ]language summary$",
}
KEYS: dict[str, tuple[str, ...]] = {
    BOXES: tuple(f"{BOXES}.{name}" for name in BOX_HEADINGS),
    GRAPHICAL: tuple(f"{GRAPHICAL}.{name}" for name in (
        "required", "width_px", "height_px", "min_width_px", "min_height_px", "aspect_ratio",
        "min_dpi", "formats", "max_file_mb", "max_words", "max_labels", "alt_text_max_chars",
        "min_text_pt")),
    ARTWORK: tuple(f"{ARTWORK}.{name}" for name in (
        "formats", "min_dpi", "max_dpi", "widths_mm", "max_height_mm", "max_file_mb",
        "min_text_pt", "min_line_pt", "legend_words", "alt_text", "alt_text_max_chars", "print",
        "applies_from")),
}  # fmt: skip
#: How a line names each block.
NAMED = {BOXES: "the boxes beside the abstract", GRAPHICAL: "the graphical abstract",
         ARTWORK: "the figures' files"}  # fmt: skip
#: Of a box, what is no rule of the page: where the box was read, and how LaTeX writes it.
NOT_THE_PAGE_S = (*PAGE_KEYS, "environment")
#: The kinds of figure a resolution is given for.
FIGURE_KINDS = {"halftone": "halftone", "combination": "combination", "line_art": "line art"}

_YES = {"yes": True, "true": True, "no": False, "false": False}
#: A number as a person types it: with a separator of thousands or a decimal mark. "0.500" is a
#: half.
_THOUSANDS = re.compile(r"[1-9][0-9]{0,2}(?:[,. '\u00a0\u2009\u202f\u2019][0-9]{3}){1,2}")
_DECIMAL = re.compile(r"([0-9]{1,7})(?:[.,]([0-9]{1,3}))?")
_RATIO = re.compile(r"([0-9]+(?:\.[0-9]+)?) ?(?::|/|x|\u00d7|by) ?([0-9]+(?:\.[0-9]+)?)", re.I)


class Wrong(ValueError):
    """What is typed is no value of the rule: the message says why."""


def block_of(key: str) -> str | None:
    """The block the rule `key` is of, or None for one of the paper's own text."""
    block = key.partition(".")[0]
    return block if block in KEYS and key != block else None


def by_fields(key: str) -> bool:
    """Whether the rule's value is typed a field at a time, `items_max=5`."""
    return block_of(key) == BOXES or key == f"{ARTWORK}.min_dpi"


def of_the_page(key: str, value: object) -> object:
    """What the page says of the rule: of a box, all but where it was read and how it is built."""
    if block_of(key) != BOXES or not isinstance(value, Mapping):
        return value
    return {name: held for name, held in value.items() if name not in NOT_THE_PAGE_S}


# --------------------------------------------------------------------------- as it is typed


def value_of(key: str, typed: Sequence[str], was: object = None) -> object:
    """The value that is typed for the rule, `typed` once for each `--value`. `was` is what the
    profile has: a field of it that is not typed stays. Raises Wrong."""
    block, _dot, name = key.partition(".")
    whole = load_schema("journal")["properties"][block]
    if block == BOXES:
        return _box(key, name, whole["items"]["properties"], typed, was)
    spec = whole["properties"][name]
    if spec.get("type") == "object":
        return _fields(key, spec["properties"], typed, dict(was or {}))
    if spec.get("type") == "array":
        made = [_one(key, spec["items"], one) for one in typed]
        if len(made) != len(set(made)):
            raise Wrong(f"{key} is given one value twice")
        return made
    if len(typed) > 1:
        raise Wrong(f"{key} takes one --value, and {len(typed)} were given")
    return _one(key, spec, typed[0])


def _box(key: str, name: str, properties: Mapping[str, Any], typed: Sequence[str],
         was: object) -> dict[str, Any]:  # fmt: skip
    takes = {one: spec for one, spec in properties.items()
             if one != "id" and one not in NOT_THE_PAGE_S}  # fmt: skip
    had = of_the_page(key, was) if was else {"id": name, "heading": BOX_HEADINGS[name]}
    made = _fields(key, takes, typed, dict(had))
    if "heading" not in made:
        raise Wrong(f"{key} needs a heading: the box is looked for under it")
    least, most = made.get("items_min"), made.get("items_max")
    if least is not None and most is not None and least > most:
        raise Wrong(f"{key} has an items_min of {least} and an items_max of {most}")
    return made


def _fields(key: str, takes: Mapping[str, Any], typed: Sequence[str],
            had: dict[str, Any]) -> dict[str, Any]:  # fmt: skip
    """`had` with each field typed, `name=value`, in its place. A list takes its field again for
    each of its entries."""
    lists: dict[str, list[object]] = {}
    for one in typed:
        name, sign, said = (part.strip() for part in one.partition("="))
        if not sign or name not in takes:
            raise Wrong(f"{key} takes {', '.join(f'{field}=' for field in takes)} each with its "
                        f"value, and {one!r} is none of them")  # fmt: skip
        spec, named = takes[name], f"{key} {name}"
        if not said:
            had.pop(name, None)
        elif spec.get("type") == "array":
            lists.setdefault(name, []).append(_one(named, spec["items"], said))
        elif name == "heading":
            had[name] = _heading(named, said)
        else:
            had[name] = _one(named, spec, said)
    made = {**had, **lists}
    if not made:
        raise Wrong(f"{key} is left with no value: take it out with --take-out {key}")
    return made


def _heading(named: str, typed: str) -> str:
    """What finds the box: the heading as the page writes it, or a pattern as the profile has
    one, which is known by its `^` and its `$`."""
    if typed.startswith("^") and typed.endswith("$"):
        try:
            re.compile(typed)
        except re.error as exc:
            raise Wrong(f"{named} is no regular expression, {typed!r}: {exc}") from None
        return typed
    return "^" + " ".join(map(re.escape, typed.split())) + "$"


def _one(named: str, spec: Mapping[str, Any], typed: str) -> Any:
    """One value, as the schema types it."""
    if "enum" in spec:
        typed = typed.removeprefix(".")
        found = next((one for one in spec["enum"] if one.casefold() == typed.casefold()), None)
        if found is None:
            raise Wrong(f"{named} is one of {', '.join(spec['enum'])}, and {typed!r} is not")
        return found
    if spec["type"] == "boolean":
        if typed.casefold() not in _YES:
            raise Wrong(f"{named} is yes or no, and not {typed!r}")
        return _YES[typed.casefold()]
    if spec["type"] in ("integer", "number"):
        return _number(named, spec, typed)
    if "pattern" in spec:  # the one there is: a width to a height
        ratio = _RATIO.fullmatch(typed)
        if ratio is None:
            raise Wrong(f"{named} is a width to a height, such as 16:9, and {typed!r} is not")
        return f"{ratio[1]}:{ratio[2]}"
    return typed


def _number(named: str, spec: Mapping[str, Any], typed: str) -> int | float:
    number: int | float | None = None
    if _THOUSANDS.fullmatch(typed):
        number = int(re.sub(r"[^0-9]", "", typed))
    elif (found := _DECIMAL.fullmatch(typed)) is not None:
        number = float(f"{found[1]}.{found[2] or 0}")
        number = int(number) if number.is_integer() else number
    whole = spec["type"] == "integer"
    least = spec.get("minimum", 0)
    if number is None or number < least or (whole and number != int(number)) or (
        number == 0 and "exclusiveMinimum" in spec
    ):
        what = f"a whole number from {least}" if whole else "a number above 0"
        raise Wrong(f"{named} is {what}, and {typed!r} is not")
    return number


# ----------------------------------------------------------------------------- as it is said


def said(value: Mapping[str, Any]) -> str | None:
    """A box, or the resolution of each kind of figure, in words; None for a value of another
    rule."""
    if value and value.keys() <= FIGURE_KINDS.keys():
        return ", ".join(f"{FIGURE_KINDS[kind]} {value[kind]}" for kind in FIGURE_KINDS
                         if kind in value)  # fmt: skip
    if "heading" not in value or "id" not in value:
        return None
    least, most = value.get("items_min"), value.get("items_max")
    items = (f"{least} to {most} items" if least and most and least != most
             else f"{most} item(s)" if least and most
             else f"at least {least} item(s)" if least
             else f"at most {most} item(s)" if most else "")  # fmt: skip
    each = [f"{value[name]} {of}" for name, of in (("item_max_chars", "characters"),
                                                  ("item_max_words", "words")) if name in value]
    return ", ".join(filter(None, (
        {True: "required", False: "asked for"}.get(value.get("required")),
        items,
        "an item of at most " + " and ".join(each) if each else "",
        f"at most {value['max_words']} words in all" if "max_words" in value else "",
        "with " + ", ".join(value["headings"]) if value.get("headings") else "",
        {"separate": "as a file of its own", "manuscript": "in the manuscript"}.get(
            str(value.get("file"))),
    )))  # fmt: skip


__all__ = ["ARTWORK", "BOXES", "BOX_HEADINGS", "GRAPHICAL", "KEYS", "NAMED", "Wrong", "block_of",
           "by_fields", "of_the_page", "said", "value_of"]  # fmt: skip
