"""One rule of a journal's profile written, taken out or said not to be there, in the profile's own
text: `with_rule`.

A profile is a file somebody filled and commented, by hand or with an agent, so nothing here writes
it again from what it holds. A rule stands in up to four places of it: its value, its words under
`quotes:`, and what a person said of it, under `confirmed:` or `no_rule:`. Each is replaced where it
stands, added after the last of its block, or taken out with its lines, and the rest of the file
keeps its bytes. A comment beside a line that goes stays, on a line of its own.

Of a box, where it was read and how LaTeX writes it are no part of the rule, and stay with it. A
word on a whole block, `--no-rule figures`, goes once a rule of the block is given.

A block that is not there is added at the end of the file. An empty one between braces, `quotes: {}`
in the template, is opened. What `set` refuses of `paper.yaml` is refused here (`paper_edit`): an
anchor, a key written twice, a list with a comment among its entries; and so is an entry added to a
block written between braces. The text is then read back, and has to be the profile as it was with
these places changed.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import yaml

from manuscript_guard import journal_blocks, paper_edit
from manuscript_guard.ai_use_declared import _ends_in_a_comment, _last_line_end, comments_in
from manuscript_guard.paper_edit import Refused, written

STATEMENTS, MANUAL = "required_statements", "manual"
QUOTES, CONFIRMED, NO_RULE = "quotes", "confirmed", "no_rule"
REFERENCES = "references"
#: The lists whose items are found by a name of theirs, and which.
NAMED_BY = {STATEMENTS: "id", MANUAL: "rule", journal_blocks.BOXES: "id"}
#: The blocks that go with the last of what they hold: the schema takes no empty `submission`,
#: `boxes` or `graphical_abstract`, and the other two are written by this alone. Another is left as
#: `{}`, or `[]`, with its comments.
_GO_WHEN_EMPTY = frozenset({"submission", CONFIRMED, NO_RULE, journal_blocks.BOXES,
                            journal_blocks.GRAPHICAL})  # fmt: skip
#: Written as they are, and not in quotation marks: a day, which YAML reads as one.
_BARE = frozenset({"read_on"})

Where = tuple[str, ...]


def places_of(key: str, value: object) -> dict[Where, object]:
    """Where the rule filed under `key` stands in the profile, and what it has there where its
    value is `value`: None for nothing. Of `references:` its style alone, since the rest of it is
    chosen for the build. A whole block, of which a person says that the pages have no rule, has no
    value, and what it says of its page stays."""
    block, dot, name = key.partition(".")
    if key in journal_blocks.KEYS:
        return {}
    if key == REFERENCES:
        held = value if isinstance(value, Mapping) else {}
        return {(REFERENCES, one): held.get(one) for one in ("style_name", "numbered")}
    return {(block, name) if dot else (key,): value}


def with_rule(text: str, key: str, *, value: object = None, quote: str | None = None,
              confirmed: Mapping[str, str] | None = None,
              no_rule: Mapping[str, str] | None = None,
              read_at: Mapping[str, object] | None = None) -> str:  # fmt: skip
    """`text`, a profile, where the rule `key` has this value, these words and this word of a
    person's, each None for none, and nothing else is changed. `read_at` is what a block that is
    not there yet says of its page, before its first rule. Raises `paper_edit.Refused` where that
    cannot be done."""
    block, had = journal_blocks.block_of(key), paper_edit._loaded(text)
    if block == journal_blocks.BOXES and isinstance(value, Mapping):
        was = _at(had, (block, str(value["id"])))
        value = _with_its_own(value, was if isinstance(was, Mapping) else {})
    wanted: dict[Where, object] = {}
    if read_at and value is not None and block is not None and block not in had:
        wanted = {(block, name): held for name, held in read_at.items()}
    wanted |= {**places_of(key, value), (QUOTES, key): quote, (CONFIRMED, key): confirmed,
               (NO_RULE, key): no_rule}  # fmt: skip
    if block is not None and (value is not None or _at(had, (block, key[len(block) + 1 :]))):
        # Nor does it stand where somebody wrote the rule beside it by hand.
        wanted[(NO_RULE, block)] = None
    if value is None and key == REFERENCES and quote is None:
        # The file of the style and the heading of the list are held to the words as well.
        rest = (had.get(REFERENCES) or {}).keys() - {"style_name", "numbered"}
        if rest:
            del wanted[(QUOTES, key)]
    return _with(text, wanted, key)


def _with_its_own(box: Mapping, was: Mapping) -> dict[str, object]:
    """The box as the profile has it, each field where it was, with what is no rule of the page."""
    kept = {name: box.get(name, was[name]) for name in was
            if name in box or name in journal_blocks.NOT_THE_PAGE_S}  # fmt: skip
    return {**kept, **box}


def with_manual(text: str, rule: str, quote: str | None) -> str:
    """`text`, a profile, with a rule no check reads under `manual:` in these words, or without it
    where `quote` is None. Raises as `with_rule` does."""
    entry = None if quote is None else {"rule": rule, "quote": quote}
    return _with(text, {(MANUAL, rule): entry}, MANUAL)


def _with(text: str, wanted: Mapping[Where, object], what: str) -> str:
    _root, before = paper_edit._checked_text(text)
    after, made = before, text
    for where, held in wanted.items():
        if _at(after, where) == held:
            continue
        after = _expected(after, where, held)
        made = _put(made, where, held) if held is not None else _taken(made, where)
    if made != text:
        paper_edit._read_back(made, before, after, what, "journal")
    return made


# --------------------------------------------------------------- what the profile then holds


def _at(document: Mapping, where: Where) -> object:
    """What the profile has there, None for nothing."""
    held = document.get(where[0])
    if len(where) == 1 or not held:
        return held if len(where) == 1 else None
    named = NAMED_BY.get(where[0])
    if named is None:
        return held.get(where[1]) if isinstance(held, Mapping) else None
    found = [one for one in held if isinstance(one, Mapping) and one.get(named) == where[1]]
    if len(found) > 1:
        raise Refused(f"`{where[0]}` has {len(found)} entries whose {named} is {where[1]}: take "
                      "out all but one by hand")  # fmt: skip
    return found[0] if found else None


def _expected(document: dict, where: Where, new: object) -> dict:
    """The profile with `new` there, or with nothing there where it is None."""
    block = where[0]
    if len(where) == 1:
        rest = {key: held for key, held in document.items() if key != block}
        return rest if new is None else {**rest, block: new}
    held, named = document.get(block), NAMED_BY.get(block)
    kept: Any
    if named is None:
        kept = {key: one for key, one in (held or {}).items() if key != where[1]}
        kept = kept if new is None else {**kept, where[1]: new}
    elif new is None:
        kept = [one for one in held or () if one.get(named) != where[1]]
    elif _at(document, where) is None:
        kept = [*(held or ()), new]
    else:
        kept = [new if one.get(named) == where[1] else one for one in held or ()]
    if not kept and block in _GO_WHEN_EMPTY:
        return _expected(document, (block,), None)
    return {**document, block: kept}


# ------------------------------------------------------------------- the edits of the text


def _pair(node: yaml.Node | None, name: str) -> tuple[yaml.Node, yaml.Node] | None:
    for key, value in node.value if isinstance(node, yaml.MappingNode) else ():
        if isinstance(key, yaml.ScalarNode) and key.value == name:
            return key, value
    return None


def _root(text: str) -> yaml.Node | None:
    try:
        return yaml.compose(text, Loader=yaml.SafeLoader)
    except yaml.YAMLError as exc:
        raise Refused(f"an entry could not be put beside the others: {exc}") from exc


def _line(name: str, value: object) -> str:
    """An entry on one line: a value as `set` writes it, or a person's word between braces."""
    if isinstance(value, Mapping):
        return f"{name}: {_braces(value)}"
    return f"{name}: {value if name in _BARE else written(value)}"


def _braces(entry: Mapping[str, str]) -> str:
    return "{" + ", ".join(_line(key, held) for key, held in entry.items()) + "}"


def _item(entry: Mapping[str, str], indent: str) -> list[str]:
    said = [_line(key, held) for key, held in entry.items()]
    return [f"{indent}- {said[0]}", *(f"{indent}  {line}" for line in said[1:])]


def _put(text: str, where: Where, new: Any) -> str:
    """The text with `new` there, in place of what stands there or after the last of its block."""
    root = _root(text)
    block = _pair(root, where[0])
    if len(where) == 1:
        return _over(text, block, new) if block else _at_the_end(text, [_line(where[0], new)])
    name = where[1]
    listed = where[0] in NAMED_BY
    lines = _item(new, "") if listed else [_line(name, new)]
    if block is None:
        return _at_the_end(text, [f"{where[0]}:", *(f"  {line}" for line in lines)])
    held = block[1]
    if isinstance(held, yaml.CollectionNode) and held.flow_style and not held.value:
        return _opened(text, where[0], held, [f"  {line}" for line in lines])
    if listed:
        item = _item_of(held, NAMED_BY[where[0]], name)
        if item is not None:
            return _each_over(text, item, new)
    elif (there := _pair(held, name)) is not None:
        return _over(text, there, new)
    if not isinstance(held, yaml.CollectionNode) or held.flow_style:
        raise Refused(f"`{where[0]}` is written between braces or brackets, which `journal` adds "
                      "nothing to; write each of its entries on lines of its own")  # fmt: skip
    return _after(text, block, " " * held.start_mark.column, lines)


def _over(text: str, there: tuple[yaml.Node, yaml.Node], new: Any) -> str:
    """The text with the value there replaced, whatever stands beside it kept."""
    held = there[1]
    if not isinstance(new, Mapping):
        return paper_edit._replaced(text, *there, new, sentences=True)
    if isinstance(held, yaml.MappingNode) and held.flow_style:
        if held.start_mark.line != held.end_mark.line:
            raise Refused(f"`{there[0].value}` is written between braces over several lines; put "
                          "it on one")  # fmt: skip
        return text[: held.start_mark.index] + _braces(new) + text[held.end_mark.index :]
    return _each_over(text, held, new)


def _each_over(text: str, held: yaml.Node, new: Mapping[str, str]) -> str:
    """The text with each entry of `new` in the mapping `held`, and no other of its own."""
    if not isinstance(held, yaml.MappingNode):
        raise Refused("it holds an entry that is not one `key: value` to a line")
    if held.flow_style:
        if held.start_mark.line != held.end_mark.line:
            raise Refused("it holds an entry between braces over several lines; put it on one")
        return text[: held.start_mark.index] + _braces(new) + text[held.end_mark.index :]
    # From the last to the first, so that what is still to be edited stands where it was read.
    added = [_line(key, one) for key, one in new.items() if _pair(held, key) is None]
    if added:
        text = _after(text, (held.value[0][0], held), " " * held.start_mark.column, added)
    for there in reversed(held.value):
        key = there[0].value
        if key not in new:
            text = _gone(text, there[0].start_mark.index, there)
        elif _read(there[1]) != new[key]:
            text = paper_edit._replaced(text, *there, new[key], sentences=True)
    return text


def _read(held: yaml.Node) -> object:
    """What a value of the file is, as the profile reads it."""
    return paper_edit._plain(yaml.SafeLoader("").construct_document(held))


def _after(text: str, block: tuple[yaml.Node, yaml.Node], indent: str,
           lines: Sequence[str]) -> str:  # fmt: skip
    """The text with `lines` right after the last line of the block's own."""
    end = paper_edit._line_break(text)
    finish = _last_line_end(text, block)
    return text[:finish] + "".join(f"{end}{indent}{line}" for line in lines) + text[finish:]


def _opened(text: str, name: str, held: yaml.Node, lines: Sequence[str]) -> str:
    """The text with an empty block, `{}` or `[]`, filled with `lines`. A comment beside it stays
    beside its name."""
    if held.start_mark.line != held.end_mark.line:
        raise Refused(f"`{name}` is empty over several lines; write it on one")
    end = paper_edit._line_break(text)
    after = paper_edit._line_end(text, held.end_mark.index)
    kept = text[: held.start_mark.index].rstrip(" \t") + text[held.end_mark.index : after]
    return kept.rstrip(" \t") + end + end.join(lines) + text[after:]


def _at_the_end(text: str, lines: Sequence[str]) -> str:
    end = paper_edit._line_break(text)
    body = text if not text or text.endswith(("\n", "\r")) else text + end
    apart = "" if not body or body.endswith(end * 2) or _ends_in_a_comment(body) else end
    return body + apart + end.join(lines) + end


def _item_of(held: yaml.Node, named: str, name: str) -> yaml.Node | None:
    """The item of a list whose `named` is `name`."""
    for item in held.value if isinstance(held, yaml.SequenceNode) else ():
        found = _pair(item, named)
        if found is not None and found[1].value == name:
            return item
    return None


def _taken(text: str, where: Where) -> str:
    """The text without what stands there, its lines and all, and with the comments in them."""
    block = _pair(_root(text), where[0])
    if len(where) == 1:
        return _gone(text, block[0].start_mark.index, block)
    held = block[1]
    if not isinstance(held, yaml.CollectionNode) or held.flow_style:
        raise Refused(f"`{where[0]}` is written between braces or brackets, which `journal` takes "
                      "nothing out of; write each of its entries on lines of its own")  # fmt: skip
    last = len(held.value) == 1
    if last and where[0] in _GO_WHEN_EMPTY:
        return _gone(text, block[0].start_mark.index, block)
    if where[0] in NAMED_BY:
        item = _item_of(held, NAMED_BY[where[0]], where[1])
        there = (item, item) if item.flow_style else (item.value[0][0], item)
        start = item.start_mark.index
        begins = text[paper_edit._line_start(text, start) : start].strip(" \t")
        if begins != "-":
            raise Refused(f"an entry of `{where[0]}` does not begin on the line of its dash; put "
                          "it there")  # fmt: skip
    else:
        there = _pair(held, where[1])
        start = there[0].start_mark.index
    made = _gone(text, start, there)
    if not last:
        return made
    colon = text.index(":", block[0].end_mark.index) + 1
    return made[:colon] + (" []" if where[0] in NAMED_BY else " {}") + made[colon:]


def _gone(text: str, at: int, there: tuple[yaml.Node, yaml.Node]) -> str:
    """The text without the whole lines from the one `at` is on to the last of `there`. What the
    author wrote beside them stays: each comment, on a line of its own."""
    start = paper_edit._line_start(text, at)
    finish = _last_line_end(text, there)
    indent = " " * (at - start) if text[start:at].isspace() else ""
    kept = [indent + one for one in comments_in(text[start:finish], start, there[1])]
    broken = text[finish : finish + 2]
    after = finish + (2 if broken == "\r\n" else len(broken[:1]))
    end = paper_edit._line_break(text)
    return text[:start] + "".join(line + end for line in kept) + text[after:]


__all__ = ["CONFIRMED", "MANUAL", "NO_RULE", "QUOTES", "places_of", "with_manual", "with_rule"]
