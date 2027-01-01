"""One point of a revision round added, changed or taken out, and every other line of the
round's file kept as it was typed (`respond --point`).

The file is the authors' and its points hold their words, with comments of their own between
them. A YAML library that loads it and writes it back drops the comments and lays every reply
out again, so this edits the text: the lines of what changes are replaced, and no other, one
change at a time, the file read again before the next. The result is read back, and has to be
what was there with those changes. What an edit of the text could get wrong is refused before
it: a point between braces, an anchor or an alias, a key written twice.
"""

from __future__ import annotations

import copy
import re
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from typing import Any

import yaml

from manuscript_guard.contracts._schema import ContractError
from manuscript_guard.gates.revision import TEMPLATE_COMMENT
from manuscript_guard.said import say

#: A point's keys, in the order a point is written in.
KEYS = ("id", "where", "comment", "response", "changed", "rebutted")
#: What the round's schema takes for the name of a reviewer.
REVIEWER = re.compile(r"[a-z0-9][a-z0-9-]*")


class PointRefusedError(ContractError):
    """The file is left as it was, and the sentence says why."""


@dataclass(frozen=True)
class Edit:
    """What is done to one point. `words` replaces what each of its keys holds, or takes the
    key out where it is empty; `claims` are added to what the point says changed, and those
    `without` names, counted from 1 as they stand, are taken out."""

    point: str
    reviewer: str | None = None
    words: dict[str, str] = field(default_factory=dict)
    claims: tuple[dict[str, str], ...] = ()
    without: tuple[int, ...] = ()
    remove: bool = False


@dataclass(frozen=True)
class _Splice:
    """The text between two offsets, and what takes its place."""

    start: int
    end: int
    new: str = ""


class _Dumper(yaml.SafeDumper):
    """Writes words over several lines as a block, as a person types them."""

    def increase_indent(self, flow=False, indentless=False):
        return super().increase_indent(flow, False)


_Dumper.add_representer(str, lambda dumper, text: dumper.represent_scalar(
    "tag:yaml.org,2002:str", text, style="|" if "\n" in text else None))  # fmt: skip


def edited(typed: str, edit: Edit) -> str:
    """`typed`, a round's file, with `edit` done to it, its line ends as they were."""
    ends = "\r\n" if "\r\n" in typed else "\n"
    if not typed.endswith("\n"):
        # A file saved with no line end after its last line has its last words end without one.
        typed += ends
    root, before = _read(typed.replace("\r\n", "\n"))
    wanted = copy.deepcopy(before)
    try:
        steps = list(_steps(root, before, edit))
        _no_remark_goes(typed.replace("\r\n", "\n"), root, before, edit)
        for one in steps:
            text = typed.replace("\r\n", "\n")
            splice = _change(text, yaml.compose(text, Loader=yaml.SafeLoader), wanted, one)
            typed = _spliced(typed, splice, ends) if splice is not None else typed
        after = yaml.safe_load(typed)
    except yaml.YAMLError:
        after = None
    if after != wanted:
        raise PointRefusedError(say(
            "point {point} is laid out in a way this cannot change without changing more than "
            "the point; edit the round's file by hand", point=edit.point))  # fmt: skip
    return typed


def added(typed: str, reviewers: list[dict[str, Any]]) -> str:
    """`typed`, a round's file, with the points of `reviewers` after those each has there, and
    a reviewer it does not have after the others; or in the place of the point `respond --open`
    writes to be filled. They are put in at once: the file is read again for each `edited`."""
    ends = "\r\n" if "\r\n" in typed else "\n"
    if not typed.endswith("\n"):
        typed += ends
    text = typed.replace("\r\n", "\n")
    root, before = _read(text)
    wanted, node, splices = copy.deepcopy(before), _value(root, "reviewers"), []
    if only_opened(before):
        wanted["reviewers"], first = copy.deepcopy(reviewers), node.value[0]
        column = node.start_mark.column
        _holds_no_remark(text, _dash(text, first), first)
        said = ("\n" + " " * column).join(_item(one, column) for one in reviewers)
        splices.append(_Splice(_dash(text, first), _end(text, first), said))
    else:
        held = {one["id"]: at for at, one in enumerate(before["reviewers"])}
        new = [one for one in reviewers if one["id"] not in held]
        if new:
            splices.append(_after(text, node, *new))
            wanted["reviewers"] += copy.deepcopy(new)
        # What stands last goes in first, so that no place moves before it is used, and a new
        # reviewer before the points of the one it comes after.
        for one in sorted(reviewers, key=lambda one: held.get(one["id"], -1), reverse=True):
            if one["id"] in held:
                at = held[one["id"]]
                splices.append(_after(text, _value(node.value[at], "points"), *one["points"]))
                wanted["reviewers"][at]["points"] += copy.deepcopy(one["points"])
    for splice in splices:
        typed = _spliced(typed, splice, ends)
    try:
        after = yaml.safe_load(typed)
    except yaml.YAMLError:
        after = None
    if after != wanted:
        raise PointRefusedError(say(
            "the round's file is laid out in a way these points cannot be added to without "
            "changing more; add them by hand"))  # fmt: skip
    return typed


def _steps(root: yaml.MappingNode, document: dict, edit: Edit) -> Iterator[Edit]:
    """`edit` as changes that each touch one place of the file. The claims it adds come first,
    after those the point makes, so that the numbers of those that go still say which; those go
    from the last, for the same reason. Out of a list in brackets, which is written again whole,
    they go at once: one by one, a remark beside it went with the last one left."""
    at = _found(document, edit)
    if at is None or edit.remove:
        yield edit
        return
    count = len(document["reviewers"][at[0]]["points"][at[1]].get("changed") or [])
    beyond = [number for number in edit.without if not 1 <= number <= count]
    if beyond:
        raise PointRefusedError(say(
            "point {point} claims {count} change, and none is number {number}" if count == 1
            else "point {point} claims {count} changes, and none is number {number}",
            point=edit.point, count=count, number=beyond[0]))  # fmt: skip
    alone = replace(edit, words={}, claims=(), without=())
    if edit.claims:
        yield replace(alone, claims=edit.claims)
    gone = sorted(set(edit.without), reverse=True)
    if gone and not edit.claims and _value(_point(root, *at), "changed").flow_style:
        yield replace(alone, without=tuple(gone))
        gone = []
    for number in gone:
        yield replace(alone, without=(number,))
    for key, words in edit.words.items():
        yield replace(alone, words={key: words})


def _no_remark_goes(text: str, root: yaml.MappingNode, document: dict, edit: Edit) -> None:
    """Refuses where a remark of the authors' would go with the words `edit` replaces or takes out,
    and nothing would say so. Asked before anything is changed, so that the line it names is the
    file's."""
    at = _found(document, edit)
    if at is None:
        return
    (by, which), reviewers = at, _value(root, "reviewers")
    points = _value(reviewers.value[by], "points")
    node, point = points.value[which], document["reviewers"][by]["points"][which]
    if edit.remove:
        gone = node if len(points.value) > 1 else reviewers.value[by]
        if gone is node or len(reviewers.value) > 1:  # the round's only point stays: `_removed`
            _takes_no_remark(text, _dash(text, gone), gone, _without(text, gone))
        return
    if node.flow_style:
        return  # `_change` says so
    pairs = {name.value: (name, value) for name, value in node.value}
    for key, words in edit.words.items():
        if key not in pairs or key == "comment" and not words.strip():
            continue  # a comment is never left empty: `_worded` says so
        name, value = pairs[key]
        if not words and key != "response":  # taken out, where it is empty already too
            _takes_no_remark(text, name.end_mark.index, value, _line_out(text, node, key))
        elif point.get(key) != words:
            _holds_no_remark(text, name.end_mark.index, value)
    if not edit.without:
        return
    name, value = pairs["changed"]
    if len(set(edit.without)) == len(value.value) and not edit.claims:
        _takes_no_remark(text, name.end_mark.index, value, _line_out(text, node, "changed"))
    elif not value.flow_style:
        for claim in (value.value[number - 1] for number in sorted(set(edit.without))):
            _takes_no_remark(text, _dash(text, claim), claim, _without(text, claim))


def _spliced(typed: str, one: _Splice, ends: str) -> str:
    """`typed` with `one` done to it, whose places are counted with each line end as one
    character."""
    places = [at for at in range(len(typed)) if typed[at : at + 2] != "\r\n"]
    places.append(len(typed))
    start, end = places[one.start], places[one.end]
    if start and typed[start - 1 : start + 1] == "\r\n":
        start -= 1
    if end and typed[end - 1 : end + 1] == "\r\n":
        end -= 1
    return typed[:start] + one.new.replace("\n", ends) + typed[end:]


def _read(text: str) -> tuple[yaml.MappingNode, dict]:
    """The file as YAML composes it and as it loads; refused where an edit of some of its lines
    could change others."""
    for token in yaml.scan(text, Loader=yaml.SafeLoader):
        if isinstance(token, yaml.AnchorToken | yaml.AliasToken):
            raise PointRefusedError(say(
                "line {line} of the file holds an anchor or an alias, through which one edit can "
                "change another place; write the words out where they are used",
                line=token.start_mark.line + 1))  # fmt: skip
    root = yaml.compose(text, Loader=yaml.SafeLoader)
    nodes = [root]
    while nodes:
        node = nodes.pop()
        if isinstance(node, yaml.SequenceNode):
            nodes += node.value
        elif isinstance(node, yaml.MappingNode):
            seen: set[str] = set()
            for key, value in node.value:
                if key.value in seen:
                    raise PointRefusedError(say(
                        "`{key}` is written twice in one place, on line {line} of the file the "
                        "second time; take one out",
                        key=key.value, line=key.start_mark.line + 1))  # fmt: skip
                seen.add(key.value)
                nodes.append(value)
    return root, yaml.safe_load(text)


# ------------------------------------------------------------------------ what is changed


def _change(text: str, root: yaml.MappingNode, wanted: dict, edit: Edit) -> _Splice | None:
    """What does `edit`, one of `_steps`, None where there is nothing to do; and `wanted`, the
    document, changed as it says."""
    reviewers = _value(root, "reviewers")
    at = _found(wanted, edit)
    if at is None:
        return _added(text, reviewers, wanted, edit)
    by, which = at
    points = _value(reviewers.value[by], "points")
    if edit.remove:
        return _removed(text, reviewers, points, wanted, by, which)
    node, point = points.value[which], wanted["reviewers"][by]["points"][which]
    if not isinstance(node, yaml.MappingNode) or node.flow_style:
        raise PointRefusedError(say(
            "point {point} is written between braces; write it one `key: value` to a line",
            point=edit.point))  # fmt: skip
    for key, words in edit.words.items():
        return _worded(text, node, point, key, words)
    return _claimed(text, node, point, edit)


def _found(document: dict, edit: Edit) -> tuple[int, int] | None:
    """Where the point `edit` names stands, None where there is none; refused where two
    reviewers have one of that name and it does not say whose."""
    places = [(by, which) for by, reviewer in enumerate(document["reviewers"])
              for which, point in enumerate(reviewer["points"])
              if point["id"] == edit.point and edit.reviewer in (None, reviewer["id"])]  # fmt: skip
    if len(places) > 1:
        raise PointRefusedError(say(
            "point {point} is the name of more than one point, of {reviewers}: say whose with "
            "`--reviewer`", point=edit.point,
            reviewers=[document["reviewers"][by]["id"] for by, _which in places]))  # fmt: skip
    return places[0] if places else None


def _added(text: str, reviewers: yaml.SequenceNode, wanted: dict, edit: Edit) -> _Splice:
    """The point `edit` names, which the round does not have, after its reviewer's others."""
    comment = edit.words.get("comment", "").strip()
    if edit.remove or not comment or edit.reviewer is None:
        raise PointRefusedError(say(
            "the round has no point {point}. To add it, give the reviewer and the comment: "
            "`--reviewer reviewer-1 --comment 'what they wrote'`", point=edit.point))  # fmt: skip
    if not REVIEWER.fullmatch(edit.reviewer):
        raise PointRefusedError(say(
            "a reviewer is named in small letters, figures and hyphens, such as reviewer-2 or "
            "editor, and not {reviewer}", reviewer=edit.reviewer))  # fmt: skip
    held = {"id": edit.point, "response": "", **{k: v for k, v in edit.words.items() if v}}
    if edit.claims:
        held["changed"] = list(edit.claims)
    new = {key: held[key] for key in KEYS if key in held}
    if only_opened(wanted):
        wanted["reviewers"] = [{"id": edit.reviewer, "points": [new]}]
        first = reviewers.value[0]
        _holds_no_remark(text, _dash(text, first), first)
        new = _item(wanted["reviewers"][0], reviewers.start_mark.column)
        return _Splice(_dash(text, first), _end(text, first), new)
    for by, reviewer in enumerate(wanted["reviewers"]):
        if reviewer["id"] == edit.reviewer:
            reviewer["points"].append(new)
            return _after(text, _value(reviewers.value[by], "points"), new)
    wanted["reviewers"].append({"id": edit.reviewer, "points": [new]})
    return _after(text, reviewers, wanted["reviewers"][-1])


def only_opened(document: dict) -> bool:
    """Whether the round holds nothing but the point `respond --open` writes to be filled."""
    points = [point for by in document["reviewers"] for point in by["points"]]
    return len(points) == 1 and points[0]["comment"].strip() == TEMPLATE_COMMENT and not any(
        points[0].get(key) for key in ("response", "changed", "rebutted"))  # fmt: skip


def _removed(text: str, reviewers: yaml.SequenceNode, points: yaml.SequenceNode, wanted: dict,
             by: int, which: int) -> _Splice:  # fmt: skip
    """The point taken out, with its reviewer where it was their only one."""
    held = wanted["reviewers"]
    if len(held[by]["points"]) > 1:
        del held[by]["points"][which]
        return _without(text, points.value[which])
    if len(held) == 1:
        raise PointRefusedError(say(
            "it is the only point of the round, which has at least one: change it instead"))
    del held[by]
    return _without(text, reviewers.value[by])


def _worded(
    text: str, node: yaml.MappingNode, point: dict, key: str, words: str
) -> _Splice | None:
    """The words `key` of the point holds replaced, written where it had none, or taken out."""
    pairs = {name.value: (name, value) for name, value in node.value}
    if key == "comment" and not words.strip():
        raise PointRefusedError(say("a point has the reviewer's words: its comment is not empty"))
    if not words and key != "response":
        point.pop(key, None)
        return _line_out(text, node, key) if key in pairs else None
    if point.get(key) == words:
        return None
    point[key] = words
    return _written(text, node, pairs, key, words)


def _claimed(text: str, node: yaml.MappingNode, point: dict, edit: Edit) -> _Splice:
    """The claims of `edit` added after those the point makes, or the one it names taken out, or
    those, of a list in brackets."""
    held = point.get("changed") or []
    pairs = {name.value: (name, value) for name, value in node.value}
    value = pairs["changed"][1] if "changed" in pairs else None
    point["changed"] = [entry for at, entry in enumerate(held, 1) if at not in edit.without]
    point["changed"] += edit.claims
    if not point["changed"]:
        del point["changed"]
        return _line_out(text, node, "changed")
    if not held or not isinstance(value, yaml.SequenceNode) or value.flow_style:
        return _written(text, node, pairs, "changed", point["changed"])
    if edit.claims:
        return _after(text, value, *edit.claims)
    return _without(text, value.value[edit.without[0] - 1])


# ------------------------------------------------------------------- where it is written


def _value(node: yaml.Node, key: str) -> Any:
    return next(value for name, value in node.value if name.value == key)


def _point(root: yaml.MappingNode, by: int, which: int) -> yaml.MappingNode:
    return _value(_value(root, "reviewers").value[by], "points").value[which]


def _line_end(text: str, at: int) -> int:
    found = text.find("\n", at)
    return len(text) if found < 0 else found


def _dash(text: str, item: yaml.Node) -> int:
    """Where the `-` of a list's item stands: on the line the item opens on, or on one above
    it, past the comments between them."""
    end = item.start_mark.index
    while True:
        start = text.rfind("\n", 0, end) + 1
        found = text[start:end].split("#")[0].rfind("-")
        if found >= 0:
            return start + found
        end = start - 1


def _end(text: str, node: yaml.Node) -> int:
    """Where what `node` holds ends: YAML ends a block at the next thing after it, the comments
    and the blank lines between them included, which are not the node's."""
    start, end = node.start_mark.index, node.end_mark.index
    if isinstance(node, yaml.ScalarNode):
        if node.style not in ("|", ">"):
            return end
        # `|+` keeps the blank lines after it as its own.
        return end if "+" in text[start : _line_end(text, start)] else max(
            len(text[:end].rstrip()), _line_end(text, start))  # fmt: skip
    if node.flow_style or not node.value:
        return end
    last = node.value[-1]
    return _end(text, last[1] if isinstance(last, tuple) else last)


def _lines(value: Any, *, one_line: bool = False) -> list[str]:
    """`value` as YAML writes it at the margin, line by line."""
    if one_line:
        return [yaml.safe_dump(value, default_style='"', allow_unicode=True, width=float("inf"))
                .rstrip("\n")]  # fmt: skip
    return yaml.dump(value, Dumper=_Dumper, sort_keys=False, allow_unicode=True,
                     width=88).rstrip("\n").split("\n")  # fmt: skip


def _indented(lines: list[str], column: int) -> str:
    """The lines at `column`, but for the first, which goes where something stands already."""
    space = " " * column
    return "\n".join([lines[0], *(space + line if line else line for line in lines[1:])])


def _item(value: Any, column: int) -> str:
    return _indented(_lines([value]), column)


def _after(text: str, items: yaml.SequenceNode, *new: Any) -> _Splice:
    """Each of `new` as an item of a list, after its last."""
    if items.flow_style:
        raise PointRefusedError(say(
            "line {line} of the round's file holds a list between brackets; write it one item "
            "to a line", line=items.start_mark.line + 1))  # fmt: skip
    column, end = items.start_mark.column, _line_end(text, _end(text, items))
    space = "\n" + " " * column
    return _Splice(end, end, "".join(space + _item(value, column) for value in new))


def _written(text: str, node: yaml.MappingNode, pairs: dict, key: str, value: Any,
             keys: tuple[str, ...] = KEYS) -> _Splice:  # fmt: skip
    """`key: value` in the place of what the key holds, or after the one of `keys` that goes
    before it."""
    column = node.start_mark.column
    if key in pairs:
        name, held = pairs[key]
        end = _end(text, held)
        _holds_no_remark(text, name.end_mark.index, held)
        rest = text[end : _line_end(text, end)].strip()
        lines = _lines({key: value})
        if rest and len(lines) > 1 and isinstance(value, str):
            # A comment after the old words, which would be read as the last of the new.
            lines = [f"{key}: {_lines(value, one_line=True)[0]}"]
        return _Splice(name.start_mark.index, end, _indented(lines, column))
    before = [name for name in keys[: keys.index(key)] if name in pairs]
    end = _line_end(text, _end(text, pairs[before[-1]][1]))
    return _Splice(end, end, "\n" + " " * column + _indented(_lines({key: value}), column))


def _holds_no_remark(text: str, start: int, node: yaml.Node) -> None:
    """Refuses where a comment stands from `start` to the end of `node`, which is about to be
    replaced: it would go with the old words, and nothing would say so."""
    at, nodes = start, [node]
    scalars: list[yaml.ScalarNode] = []
    while nodes:
        one = nodes.pop()
        if isinstance(one, yaml.ScalarNode):
            scalars.append(one)
        else:
            nodes += [held for pair in one.value for held in (
                pair if isinstance(pair, tuple) else (pair,))]  # fmt: skip
    spans = [(_line_end(text, one.start_mark.index) if one.style in ("|", ">")
              else one.start_mark.index, one.end_mark.index) for one in scalars]  # fmt: skip
    for begins, until in [*sorted(spans), (_end(text, node), 0)]:
        found = text.find("#", at, begins)
        if found >= 0:
            raise PointRefusedError(say(
                "a comment on line {line} of the file stands among the words to replace, and "
                "would go with them; move it above them first",
                line=text.count("\n", 0, found) + 1))  # fmt: skip
        at = max(at, until)


def _takes_no_remark(text: str, start: int, node: yaml.Node, splice: _Splice) -> None:
    """Refuses where a comment would go with `node`, which stands from `start` on and which `splice`
    takes out: one among its words, beside them or under them."""
    _holds_no_remark(text, start, node)
    found = text.find("#", _end(text, node), splice.end)
    if found >= 0:
        raise PointRefusedError(say(
            "a comment on line {line} of the file stands with the words to take out, and would go "
            "with them; move it above them first",
            line=text.count("\n", 0, found) + 1))  # fmt: skip


def _whole_lines(text: str, start: int, end: int) -> _Splice:
    begin = text.rfind("\n", 0, start) + 1
    return _Splice(begin, min(_line_end(text, end) + 1, len(text)))


def _without(text: str, item: yaml.Node) -> _Splice:
    return _whole_lines(text, _dash(text, item), _end(text, item))


def _past_its_remarks(text: str, end: int, column: int) -> int:
    """The end of the comments after `end`, a line's, that stand deeper than the key at
    `column`: they are under it, and left alone would be read into a block of words above."""
    at = end
    while at < len(text):
        start, at = at + 1, _line_end(text, at + 1)
        line = text[start:at]
        if line.strip():
            if not line.lstrip().startswith("#") or len(line) - len(line.lstrip()) <= column:
                break
            end = at
    return end


def _line_out(text: str, node: yaml.MappingNode, key: str) -> _Splice:
    """The lines of one key of a point. Of its first, whose line may open on the list's `-`,
    the next one takes the place, or the `-` stands alone above the comments that part them."""
    at = next(i for i, (name, _value) in enumerate(node.value) if name.value == key)
    (name, value), *after = node.value[at:]
    dash, end = _dash(text, node), _line_end(text, _end(text, value))
    end = _past_its_remarks(text, end, name.start_mark.column)
    if at or not after or "\n" in text[dash : name.start_mark.index]:
        return _whole_lines(text, name.start_mark.index, end)
    following = after[0][0].start_mark.index
    if text[end:following].strip():
        return _Splice(dash + 1, end)
    return _Splice(name.start_mark.index, following)
