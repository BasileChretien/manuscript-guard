"""`manuscript-guard declare ai-use`: an author's word for the AI use no record shows, written under
`ai_use` in `authors.yaml`, and every other line of the file kept.

The records show what a model did in this project. That a chat in a browser drafted a paragraph,
only the authors know, so the statement is not made before one of them has said it, or said that
there was nothing (`statement.py`). This writes their answer in one piece: who says it, the day, and
every use. It is that person's own act, as `sign` is: the hooks put to them an agent that runs it,
and an agent that edits the block (`guard_rules`).

**The whole list each time.** What an author declares is that these are all. So the block is written
anew, and a use it held that is not given again is refused, and lost only with `--replace`: run a
second time for a second tool, the command would otherwise have taken the first out of the paper.
What was typed there in another form than a declaration's is refused in the same way, and shown as
YAML reads it (`gates/ai_use.unread`), and what `--replace` takes out is said.

**The file is the authors'.** The lines of the block are replaced, or it is added at the end. A
comment of theirs inside it is kept above it. The result is read back and has to be the file as it
was with this one key changed (`paper_edit`), and is put in its place only where nobody has saved
the file since (`text_files`).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from manuscript_guard import paper_edit, statement
from manuscript_guard.contracts.project import AUTHORS_FILE, Project
from manuscript_guard.paper_edit import Refused, written

KEY = "ai_use"
SCHEMA = "authors"


@dataclass(frozen=True)
class Edited:
    """The file's text with the block in it, and how many comments of the authors' that stood
    inside the old one now stand above it."""

    text: str
    moved: int = 0


# -------------------------------------------------------------------- what is declared


def uses_of(tools: Sequence[str], purposes: Sequence[str], whats: Sequence[str],
            providers: Sequence[str] = ()) -> list[dict[str, str]]:  # fmt: skip
    """Each use, from the options in the order they were given: the second tool's purpose is the
    second purpose. `Refused` where they do not pair, or a use says nothing the statement prints."""
    for option, given in (("--purpose", purposes), ("--what", whats)):
        if len(given) != len(tools):
            raise Refused(f"each --tool takes one {option}: {_times(len(tools), 'tool')} and "
                          f"{_times(len(given), option)} were given")  # fmt: skip
    if providers and len(providers) != len(tools):
        raise Refused(f"--provider is given once for each --tool or not at all, and empty for a "
                      f"tool with none: {_times(len(tools), 'tool')} and "
                      f"{_times(len(providers), '--provider')} were given")  # fmt: skip
    uses = []
    for at, tool in enumerate(tools):
        use = {"tool": _line(tool), "provider": _line(providers[at]) if providers else "",
               "purpose": purposes[at], "what": _line(whats[at])}  # fmt: skip
        if not use["tool"]:
            raise Refused("a --tool is empty: name the tool, with its version")
        if statement._declared(use) is None:
            raise Refused(f"--what says nothing of what {use['tool']} did")
        if not use["provider"]:
            del use["provider"]
        if use in uses:
            raise Refused(f"the same use of {use['tool']} is given twice")
        uses.append(use)
    return uses


def _times(count: int, what: str) -> str:
    return f"{count} {what}" + ("s" if count != 1 and not what.startswith("-") else "")


def _line(text: str) -> str:
    """What a person typed, on one line. A character no text file may hold is refused."""
    line = " ".join(text.split())
    if (wrong := yaml.reader.Reader.NON_PRINTABLE.search(line)) is not None:
        raise Refused(f"{line!r} holds the character U+{ord(wrong[0]):04X}, which a YAML file "
                      "cannot; take it out")  # fmt: skip
    return line


def _said(use: dict[str, Any]) -> tuple[str, ...]:
    """A use as it is compared with another."""
    return tuple(_line(str(use.get(key) or "")) for key in ("tool", "provider", "purpose", "what"))


def lost(before: dict | None, block: dict[str, Any]) -> list[str]:
    """What the declaration on file says that `block` no longer does, as a person is told it. What
    is there and is not read as a declaration is `unread`'s to say."""
    if before is None or not isinstance(before.get("uses"), list):
        return []
    kept = [_said(use) for use in block["uses"]]
    gone = [_shown(use) for use in before["uses"]
            if isinstance(use, dict) and _said(use) not in kept]  # fmt: skip
    if before.get("reviewed") is True and not block.get("reviewed"):
        gone.append("that the authors reviewed what the tools produced (--reviewed)")
    return gone


def _shown(use: dict[str, Any]) -> str:
    """A use in a line, without what it does not say."""
    tool, _provider, purpose, what = _said(use)
    named = ", ".join(one for one in (tool or "a use that names no tool", purpose) if one)
    return f"{named}: {what}" if what else named


def _together(said: Sequence[str]) -> str:
    """Several of them, in a sentence that goes on after them."""
    return "; ".join(said).rstrip(".")


def block_for(name: str, uses: list[dict[str, str]], *, reviewed: bool, on: date) -> dict[str, Any]:
    more = {"reviewed": True} if reviewed else {}
    return {"declared_by": name, "declared_on": on.isoformat(), **more, "uses": uses}


# ------------------------------------------------------------------- the file's text


def block_of(text: str) -> object:
    """What `text`, an `authors.yaml`, holds under the key, or None."""
    return paper_edit._loaded(text).get(KEY)


def _lines(block: dict[str, Any]) -> list[str]:
    lines = [f"{KEY}:", f"  declared_by: {written(block['declared_by'])}",
             f"  declared_on: {block['declared_on']}"]  # fmt: skip
    if block.get("reviewed"):
        lines.append("  reviewed: true")
    if not block["uses"]:
        return [*lines, "  uses: []"]
    lines.append("  uses:")
    for use in block["uses"]:
        first, *rest = use.items()
        lines.append(f"    - {first[0]}: {written(first[1])}")
        lines += [f"      {key}: {written(value)}" for key, value in rest]
    return lines


def edited(text: str, block: dict[str, Any]) -> Edited:
    """`text`, an `authors.yaml`, with `block` under `ai_use` and nothing else changed. `Refused`
    where that cannot be done."""
    root, before = paper_edit._checked_text(text)
    if before.get(KEY) == block:
        return Edited(text)
    end = paper_edit._line_break(text)
    pairs = root.value if root is not None else []
    found = next((pair for pair in pairs
                  if isinstance(pair[0], yaml.ScalarNode) and pair[0].value == KEY), None)
    if found is None:
        body = text if not text or text.endswith(("\n", "\r")) else text + end
        apart = end if body and not body.endswith(end * 2) and not _ends_in_a_comment(body) else ""
        made = Edited(body + apart + end.join(_lines(block)) + end)
    else:
        start = paper_edit._line_start(text, found[0].start_mark.index)
        finish = _last_line_end(text, found)
        kept = _comments(text[start:finish], start, found)
        made = Edited(text[:start] + end.join([*kept, *_lines(block)]) + text[finish:], len(kept))
    paper_edit._read_back(made.text, before, {**before, KEY: block}, KEY, SCHEMA)
    return made


def _ends_in_a_comment(text: str) -> bool:
    """Whether the last line is a comment: the template's, which says what the block is."""
    return text.splitlines()[-1].lstrip().startswith("#")


def _leaves(node: yaml.Node) -> Iterable[yaml.Node]:
    """The parts of a block that end where they are written: a mapping or a list one line to a key
    ends, to PyYAML, only where the next thing starts."""
    if isinstance(node, yaml.ScalarNode) or node.flow_style:
        yield node
    elif isinstance(node, yaml.MappingNode):
        for key, value in node.value:
            yield from (key, *_leaves(value))
    else:
        for item in node.value:
            yield from _leaves(item)


def _scalars(node: yaml.Node) -> Iterable[yaml.ScalarNode]:
    """Every value and key of a block that is text, between braces too."""
    if isinstance(node, yaml.ScalarNode):
        yield node
    for item in node.value if not isinstance(node, yaml.ScalarNode) else ():
        for one in item if isinstance(item, tuple) else (item,):
            yield from _scalars(one)


def _last_line_end(text: str, found: tuple[yaml.Node, yaml.Node]) -> int:
    """The end of the block's last line, the line's own end left out."""
    last = max(node.end_mark.index for node in (found[0], *_leaves(found[1])))
    begin = found[0].start_mark.index
    # A folded text ends, to PyYAML, after the blank lines that follow it.
    return paper_edit._line_end(text, begin + len(text[begin:last].rstrip()))


_COMMENT = re.compile(r"(?m)(?:^|(?<=[ \t]))#[^\r\n]*")


def _comments(block: str, at: int, found: tuple[yaml.Node, yaml.Node]) -> list[str]:
    """The comments of the authors' own in the block's text (`comments_in`): not the words of the
    template's example."""
    ours = _template_comments()
    return [said for said in comments_in(block, at, found[1]) if said not in ours]


def comments_in(block: str, at: int, value: yaml.Node) -> list[str]:
    """The comments in a block's text, which begins at `at` in the file and holds `value`: not a
    `#` in a text of its."""
    blanked = list(block)
    for node in _scalars(value):
        first, last = node.start_mark.index - at, node.end_mark.index - at
        if node.style in ("|", ">"):
            first = block.find("\n", first)  # after `>-` a comment may stand
        if first >= 0:
            blanked[first:last] = [one if one in "\r\n" else "x" for one in blanked[first:last]]
    return [one[0].rstrip() for one in _COMMENT.finditer("".join(blanked[: len(block)]))]


def _template_comments() -> frozenset[str]:
    from manuscript_guard.scaffold import AUTHORS

    example = AUTHORS[AUTHORS.index(f"# {KEY}:") :].splitlines()
    inner = [one[0].rstrip() for line in example for one in _COMMENT.finditer(line[1:])]
    return frozenset(inner)


# ---------------------------------------------------------------------------- the act


@dataclass(frozen=True)
class Declared:
    """What was written, and what `--replace` took out, for the command to say."""

    path: Path
    block: dict[str, Any]
    project: Project
    moved: int
    unchanged: bool = False
    taken: tuple[str, ...] = ()


def declare(root: Path, said: str, uses: list[dict[str, str]], *, reviewed: bool = False,
            replace: bool = False, agreed: str | None = None) -> Declared:  # fmt: skip
    """Write what the author `said` names declares. `Refused` or a `ContractError`, with the file
    as it was, where it cannot be."""
    from manuscript_guard.ai_use_told import fingerprint
    from manuscript_guard.contracts import load_project
    from manuscript_guard.gates.ai_use import declaration, unread
    from manuscript_guard.text_files import TextFiles

    path = root / AUTHORS_FILE
    files = TextFiles.at([path], root)  # before anything of it is read
    project, _report = load_project(root)
    block = block_for(_person(project, said), uses, reviewed=reviewed, on=date.today())
    if agreed is not None and agreed != fingerprint(project):
        raise Refused("what the records show, or what authors.yaml declares, has changed since it "
                      "was shown; look at it again before you declare")  # fmt: skip
    left, gone = unread(project), lost(declaration(project), block)
    if left and not replace:
        # A use that is read and not given again is named too: `--replace` takes out both.
        raise Refused("what stands under `ai_use` is not all read as a declaration, and would be "
                      f"lost: {_together([*left, *gone])}. Give every use it says, with --tool, "
                      "--purpose and --what, and --replace to take out the rest")  # fmt: skip
    if gone and not replace:
        raise Refused(f"what it declares already would be lost: {_together(gone)}. Give every use, "
                      "those declared before too, or --replace to take these out")  # fmt: skip
    mark, text = paper_edit.read(path)
    made = edited(text, block)
    if made.text == text:
        return Declared(path, block, project, 0, unchanged=True)
    files.write({path: (mark + made.text).encode("utf-8")})
    return Declared(path, block, load_project(root)[0], made.moved, taken=(*left, *gone))


def _person(project: Project, said: str) -> str:
    """The author's name as `authors.yaml` gives it."""
    from manuscript_guard.approvals import NoSuchAuthor, find_author, name_of
    from manuscript_guard.signatures import names_a_model

    try:
        name = name_of(find_author(project, said)) if said.strip() else ""
    except NoSuchAuthor as exc:
        raise Refused(str(exc)) from exc
    if not name:
        raise Refused("--as names nobody: give an author's name as authors.yaml has it")
    if names_a_model(name):
        raise Refused(f"{name} is a model's name, and only a person can say which tools the "
                      "authors used")  # fmt: skip
    return name


__all__ = ["Declared", "Edited", "block_of", "declare", "edited", "uses_of"]
