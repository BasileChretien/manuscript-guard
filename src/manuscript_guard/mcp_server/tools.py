"""What an agent may run through `manuscript-guard mcp`, and the guards each call passes.

Every tool is one command line of the engine's, written here with its fixed options, so an
agent can do nothing here that the terminal cannot show. The list is closed: the tools read a
paper, build its document, gather its sources and record what they say (Basile, 2026-12-20,
"Reading, plus safe writes"). The plugin's hooks, which put a person's decisions to the person,
do not run in an MCP client, so no tool approves, signs, records a person's answer, sends the
manuscript anywhere, installs a program, runs an analysis script or changes a setting, and no
option that would is taken from the agent.

Three guards hold every call, and what is recorded has one of its own, the gate it would be
checked by (`literature/recording.py`):

- **One folder.** The person names it when they start the server, and it is not part of a paper
  above it (`Folder.holds_its_paper`). A file an agent names is inside it once its links are
  followed, or the call is refused (`Folder.inside`). What stands in the folder is read as the
  command reads it at the terminal: a link met while a folder is walked, and a path `paper.yaml`
  gives outside it, are the person's own. A tool that would write in such a place is refused
  (`Folder.keeps`), and no other.
- **No text read as an option.** One opening with `-` is refused, a file's name too. `audit`
  would take it for its next option after `--against`, whose `--lookup` sends the references
  out, and a command may hand a text on to another program, as `impact` gives git the commit:
  `--output=` would write a file. A text copied from a paper, which its command gives to no
  other program, may open with one: "-0.5" (`Tool.copied`).
- **One command at a time.** The engine has no file locks, so a call waits for the one before.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from manuscript_guard.checking.register import REGISTER
from manuscript_guard.contracts import ContractError, load_project
from manuscript_guard.contracts.literature import LEDGER_FILE
from manuscript_guard.contracts.project import find_root
from manuscript_guard.literature.copies import FOLDER, RECORD
from manuscript_guard.literature.passages import PASSAGES_FILE

#: Seconds a tool's command may run. An agent's call is not a night's work: past it, the
#: command is stopped and the agent told so.
LIMIT = 1800


class Outside(ValueError):
    """A path that is not in the paper's folder."""


@dataclass(frozen=True)
class Place:
    """Where a tool writes: `at`, in one of the project's folders by its name under `paths` of
    `paper.yaml`, or in the paper's own where `of` is empty. With `whole`, whatever stands below
    it is the engine's to write over or take away. Otherwise `at` alone is: a file put in the
    place of another takes the place of a link too, and the one it led to stays as it was."""

    of: str
    at: str = ""
    whole: bool = False


#: The last check, the digests of large inputs and the texts of the stored PDFs, which `check`
#: and `next` keep and clear (`last_check`, `digest_cache`, `text_cache`).
CACHE = (Place("build", ".cache", whole=True),)
#: The document with what it is made from, and the co-authors' checking pages with their register.
DOCUMENT = (Place("build", whole=True), Place("", os.path.dirname(REGISTER)), Place("", REGISTER))
#: The cited works' copies, and their record.
SOURCES = (Place("literature", FOLDER), Place("literature", RECORD))
#: What is recorded of them: a value with its quotation, or a passage.
VALUES = (Place("literature", LEDGER_FILE),)
PASSAGES = (Place("literature", PASSAGES_FILE),)


@dataclass(frozen=True)
class Folder:
    """The paper's folder, the only one the tools read and write."""

    root: Path

    def holds_its_paper(self) -> None:
        """`Outside` where the folder is part of a paper above it: each command looks for
        `paper.yaml` upwards, and would read and build that one. A folder of no paper is one to
        audit a paper in."""
        try:
            found = find_root(self.root)
        except ContractError:
            return
        if found != self.root.resolve():
            raise Outside(f"{self.root} is part of the paper in {found}: name that folder")

    def keeps(self, written: tuple[Place, ...]) -> None:
        """`Outside` where a place a tool writes in stands elsewhere, or links there, by itself
        or by way of what stands below it."""
        if not written:
            return
        try:
            project, _ = load_project(self.root)
        except ContractError:
            return  # No paper to write in, or one the command itself says it cannot read.
        root = Path(os.path.realpath(self.root))
        for place in written:
            waiting = [(project.path(place.of) if place.of else project.root) / place.at]
            seen: set[Path] = set()
            while waiting:
                one = waiting.pop()
                real = Path(os.path.realpath(one))
                if not real.is_relative_to(root):
                    raise Outside(f"{one} leads to {real}: the tools write in the paper's "
                                  "folder alone")  # fmt: skip
                # A link that stays in the folder is followed, once: what is written by way of
                # it is written there.
                if place.whole and real not in seen and real.is_dir():
                    seen.add(real)
                    waiting.extend(_held(one))

    def inside(self, given: str) -> str:
        """`given` as a path from the folder, or `Outside` where it, or what it links to,
        stands elsewhere."""
        root = self.root.resolve()
        found = (root / given).resolve()
        if not found.is_relative_to(root):
            raise Outside(f"{given} is not in the paper's folder, {root}: the tools take files "
                          "of that folder alone")  # fmt: skip
        return found.relative_to(root).as_posix()


def _held(folder: Path) -> list[Path]:
    """What stands in `folder`, or `Outside` where that cannot be told."""
    try:
        return sorted(folder.iterdir())
    except OSError as said:
        raise Outside(f"{folder} cannot be read ({said.strerror or said}), so whether the tools "
                      "would write in the paper's folder alone is not known") from None  # fmt: skip


@dataclass(frozen=True)
class Tool:
    """A command an agent may run: `fixed` are the options every call has."""

    name: str
    title: str
    command: str
    fixed: dict[str, Any]
    #: The options a call may set, by their name in the command's schema.
    takes: frozenset[str] = frozenset()
    #: Of those, the ones that name files.
    paths: frozenset[str] = frozenset()
    #: And the ones that hold words or a number of a paper, which may open with `-`.
    copied: frozenset[str] = frozenset()
    #: Whether it writes files the person asked for: what `check` keeps for the next run is none.
    writes: bool = False
    #: Every place it writes in, the cache `check` keeps included.
    written: tuple[Place, ...] = ()
    #: Whether it may ask something outside this computer: the first build that asks Zotero for
    #: the citations downloads Better BibTeX's filter.
    asks_the_web: bool = False


def _of(*names: str) -> frozenset[str]:
    return frozenset(names)


TOOLS: dict[str, Tool] = {tool.name: tool for tool in (
    Tool("check", "Check the paper", "check", {"json": True}, _of("stage"),
         written=CACHE),
    Tool("next_step", "What to do next", "next", {"json": True}, _of("stage"),
         written=CACHE),
    Tool("suggest_bindings", "Which typed numbers are published values", "bind", {}),
    Tool("trace_numbers", "Where each printed number comes from", "trace", {"json": True}),
    Tool("explain_file", "How each number of a file is read", "explain", {},
         _of("file"), _of("file")),
    Tool("impact", "What a changed file touches", "impact", {"json": True},
         _of("files", "since"), _of("files")),
    Tool("list_passages", "The passages recorded for cited works", "passages", {"json": True},
         _of("missing")),
    Tool("audit_paper", "Audit a paper written without manuscript-guard", "audit",
         {"json": True}, _of("paper", "against", "english", "known"), _of("paper", "against")),
    Tool("compare_versions", "Compare two versions of a paper", "compare", {"json": True},
         _of("old", "new", "response"), _of("old", "new", "response")),
    Tool("build_document", "Build the Word document", "build", {}, _of("offline"),
         writes=True, written=DOCUMENT, asks_the_web=True),
    Tool("gather_sources", "Copy the cited works into the paper's folder", "sync-sources", {},
         _of("no_fetch", "dry_run"), writes=True, written=SOURCES, asks_the_web=True),
    Tool("record_value", "Record a value of a cited work", "record", {"kind": "value"},
         _of("key", "value", "display", "unit", "citekey", "locator", "quote", "row", "column",
             "abstract_only"),
         copied=_of("value", "display", "unit", "locator", "quote", "row", "column"),
         writes=True, written=VALUES),
    Tool("record_passage", "Record the passage that supports a sentence", "record",
         {"kind": "passage"}, _of("sentence", "citekey", "passage", "locator"),
         copied=_of("sentence", "passage", "locator"), writes=True, written=PASSAGES),
)}  # fmt: skip


def values(tool: Tool, folder: Folder, given: dict[str, Any]) -> dict[str, Any]:
    """The command's values for a call: the fixed ones, and those given of the ones it takes,
    each path held to the folder. What is None was not given."""
    folder.holds_its_paper()
    folder.keeps(tool.written)
    said = {name: value for name, value in given.items() if value is not None}
    refused = sorted(set(said) - tool.takes)
    if refused:
        raise ValueError(f"{tool.name} takes no {', '.join(refused)}")
    for name, value in said.items():
        texts = [value] if isinstance(value, str) else value if isinstance(value, list) else []
        if name in tool.paths:
            texts = [folder.inside(one) for one in texts]
            said[name] = texts[0] if isinstance(value, str) else texts
        if name not in tool.copied and any(one.startswith("-") for one in texts):
            raise ValueError(f"{name} may not open with `-`")
    return {**said, **tool.fixed}
