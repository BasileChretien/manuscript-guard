"""What an agent may do in a paper's folder, and the guards each call passes.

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
  other program, may open with one: "-0.5" (`Argument.copied`).
- **One command at a time.** Two commands in one paper can write the same files, so a call waits
  for the one before, and for what the desktop app runs there, which goes first (`hold`).

A model that is given a tool is given its `says` and the `schema` of its arguments, and a call
is held to that same schema, so nothing is taken that was not described. In `mcp` its kit reads a
call first, and reads a value kindly: "yes" for true, a list written as text. A name the tool has
not is refused before the kit, which would drop it and run the call without it (`not_taken`).

Four tools are to come with the assistant of the desktop app, and none is here yet: `read_round`,
among those that read; and `propose_edit`, `propose_reply` and `offer_tool`, in a group of their own
that `mcp` will not give, since none of them runs a command. Each will put something to the person.
"""

from __future__ import annotations

import inspect
import os
from dataclasses import dataclass
from typing import Any

from manuscript_guard.agent_tools import kinds
from manuscript_guard.agent_tools.folder import (
    CACHE,
    DOCUMENT,
    PASSAGES,
    SOURCES,
    VALUES,
    Folder,
    Outside,
    Place,
)
from manuscript_guard.contracts import ContractError, load_project
from manuscript_guard.policy import STAGES

#: Seconds a tool's command may run. An agent's call is not a night's work: past it, the
#: command is stopped and the agent told so.
LIMIT = 1800


@dataclass(frozen=True)
class Argument:
    """One thing a call may give. `says` is what the agent is told of it."""

    name: str
    says: str = ""
    #: `str`, `list` for several texts, or `bool`.
    kind: type = str
    #: The only texts it may be, where they are a list.
    among: tuple[str, ...] = ()
    needed: bool = False
    #: A list that is given holds something.
    filled: bool = False
    #: Whether it names files, which are held to the paper's folder.
    file: bool = False
    #: Whether the answer quotes what stands in that file, whatever the file is.
    quoted: bool = False
    #: Whether it takes a file of the paper's text alone, whoever asks (`values`).
    of_the_text: bool = False
    #: Whether it holds words or a number of a paper, which may open with `-`.
    copied: bool = False
    #: The command's option it sets, where that has another name.
    option: str = ""
    #: Whether that option says the opposite, as `no_fetch` does of `from_the_web`: it is set
    #: when the agent says nothing, too.
    turned: bool = False

    @property
    def sets(self) -> str:
        return self.option or self.name

    def schema(self) -> dict[str, Any]:
        said: dict[str, Any] = {"type": {str: "string", list: "array", bool: "boolean"}[self.kind]}
        if self.kind is list:
            said["items"] = {"type": "string"}
        if self.filled:
            said["minItems"] = 1
        if self.among:
            said["enum"] = list(self.among)
        return said | ({"description": self.says} if self.says else {})


@dataclass(frozen=True)
class Tool:
    """A command an agent may run: `fixed` are the options every call has."""

    name: str
    title: str
    #: What the agent is told of it.
    says: str
    command: str
    fixed: dict[str, Any]
    arguments: tuple[Argument, ...] = ()
    #: Whether it writes files the person asked for: what `check` keeps for the next run is none.
    writes: bool = False
    #: Every place it writes in, the cache `check` keeps included.
    written: tuple[Place, ...] = ()
    #: Each of `kinds.KINDS` its answer can hold where the call is held to the paper's text
    #: (`values`), and all of them where a tool says nothing. The gates quote what they judge, a
    #: line of a figure's script and a reviewer's comment too, so that is so of `check`, of
    #: `next_step`, which passes on what a finding says, and of `build_document`, which says why
    #: it built nothing.
    gives: frozenset[str] = kinds.KINDS
    #: Whether it may ask something outside this computer: the first build that asks Zotero for
    #: the citations downloads Better BibTeX's filter.
    asks_the_web: bool = False

    @property
    def takes(self) -> frozenset[str]:
        """The command's options a call may set."""
        return frozenset(one.sets for one in self.arguments)

    @property
    def description(self) -> str:
        return inspect.cleandoc(self.says)

    def schema(self) -> dict[str, Any]:
        """The JSON Schema of what a call gives, and gives nothing else."""
        return {
            "type": "object",
            "properties": {one.name: one.schema() for one in self.arguments},
            "required": [one.name for one in self.arguments if one.needed],
            "additionalProperties": False,
        }


AT_STAGE = Argument("stage", "Judge as at this stage of the paper, for this call alone; the "
                    "paper's own stage otherwise.", among=tuple(STAGES))  # fmt: skip
CITEKEY = Argument("citekey", "The work's citation key, without the @.", needed=True)
LOCATOR = Argument("locator", "Where in the work, precise enough to find it: 'Table 2, p. 415', "
                   "not 'Results'.", needed=True, copied=True)  # fmt: skip

_READING = (
    Tool("check", "Check the paper", """\
        Run every gate on the paper and give the findings: which numbers are bound to no
        source, which sources, figures, declarations and reviews are missing or stale. `exit` is
        0 where nothing fails and 1 where something does. Each finding has its gate, code,
        severity, message, file, line and a hint on what to do.""",
         "check", {"json": True}, (AT_STAGE,), written=CACHE),
    Tool("next_step", "What to do next", """\
        What to do now for this paper, from one run of every gate, in order, with the
        command for each action.""",
         "next", {"json": True}, (AT_STAGE,), written=CACHE),
    Tool("suggest_bindings", "Which typed numbers are published values", """\
        Each number typed in the manuscript that is bound to no source, with the binding to
        write in its place, such as {{results.cohort.n}}, where a value the analysis or the
        literature publishes equals it, and what else could be done with it. It changes nothing:
        two values can print alike, so the sentence decides which is meant.""",
         "bind", {}, gives=frozenset({kinds.PAPER, kinds.RESULTS, kinds.REFERENCES})),
    Tool("trace_numbers", "Where each printed number comes from", """\
        Every number the paper prints, with the file and line of its binding, its key, what
        it prints, the script that made it and the data it was read from.""",
         "trace", {"json": True, "places_only": True},
         gives=frozenset({kinds.PAPER, kinds.RESULTS, kinds.REFERENCES})),
    Tool("explain_file", "How each number of a file is read", """\
        How each number of one manuscript file is read: bound, a convention, or loose, and by
        which rule.""",
         "explain", {}, (
             Argument("file", "A manuscript file, such as manuscript/main.md.", needed=True,
                      file=True, quoted=True, of_the_text=True),),
         gives=frozenset({kinds.PAPER, kinds.RESULTS})),
    Tool("impact", "What a changed file touches", """\
        What a changed file touches: the scripts, values, tables, figures and sentences that
        follow from it.""",
         "impact", {"json": True}, (
             Argument("files", "Files of the paper; with none, those changed since `since`.",
                      list, file=True),
             Argument("since", "The commit to compare with, HEAD otherwise.")),
         gives=frozenset({kinds.PAPER, kinds.RESULTS, kinds.REFERENCES})),
    Tool("list_passages", "The passages recorded for cited works", """\
        Each sentence that cites a work, with the stored copy of that work and the passage
        recorded as supporting it: found in the copy, not in it, or not checked.""",
         "passages", {"json": True}, (
             Argument("missing", "Only the sentences with no passage of any work they cite.",
                      bool),),
         gives=frozenset({kinds.PAPER, kinds.REFERENCES, kinds.PASSAGES})),
    Tool("read_text", "Read the paper's text", """\
        The manuscript as it is saved, in Markdown or LaTeX, with its bindings and citations as
        they are written. With neither argument, the files of the text and the title of each
        section: ask for that first, then for the section you need.""",
         "read", {"what": "text", "json": True}, (
             Argument("section", "The title of a section: it is given whole, with the sections "
                      "under it.", copied=True),
             Argument("file", "A file of the text, by the name the list gives it.")),
         gives=frozenset({kinds.PAPER})),
    Tool("list_results", "The results the paper can use", """\
        Each value, table and figure the text can bind: its name, how it is written in the text,
        what prints there now, and its unit, bounds and source.""",
         "read", {"what": "results", "json": True},
         gives=frozenset({kinds.RESULTS, kinds.REFERENCES})),
    Tool("list_references", "The works the paper can cite", """\
        Each work of references.bib: its citation key, how it is cited in the text, its authors
        and year, and its title.""",
         "read", {"what": "references", "json": True}, gives=frozenset({kinds.REFERENCES})),
    Tool("read_code", "Read a script of the analysis", """\
        One script of the paper's analysis or of its figures, to check the Methods against;
        without `file`, the names of the scripts there are. It gives no data file, output or
        log. Of a notebook it gives the code and the notes, and not what was printed. Keys and
        passwords it recognises read [key withheld]. Where the data custodian restricts sending,
        it can give nothing, and says so.""",
         "read", {"what": "code", "json": True}, (
             Argument("file", "A script, by the name the list gives it."),),
         gives=frozenset({kinds.CODE})),
)  # fmt: skip

_OF_OTHER_PAPERS = (
    Tool("audit_paper", "Audit a paper written without manuscript-guard", """\
        Check a paper that was not written with manuscript-guard: its numbers against each
        other and against the analysis outputs, its words and its reference list. Nothing is
        sent. A number found in an output is a match of digits, not proof that it is the right
        number. Not for a paper a journal sent the person to review or to handle: it was sent in
        confidence, and this answer quotes it to you. Tell them of `manuscript-guard confidential`,
        which keeps such a paper from every model.""",
         "audit", {"json": True}, (
             Argument("paper", "The paper: .docx, .md, .tex or .pdf files.", list, needed=True,
                      filled=True, file=True, quoted=True),
             Argument("against", "The analysis outputs to look its numbers up in: .json, .csv, "
                      ".txt or folders. Without them no number is compared with the analysis.",
                      list, filled=True, file=True, quoted=True),
             Argument("english", "The paper's English; what its spellings show, otherwise.",
                      among=("american", "british")),
             Argument("known", "Words the paper's readers know, not to be reported as "
                      "undefined.", list, filled=True))),
    Tool("compare_versions", "Compare two versions of a paper", """\
        Compare two versions of a paper: the sections, tables, numbers and citations that
        changed, and the sentences that now claim more, less or the opposite. Not for a paper a
        journal sent the person to review or to handle: it was sent in confidence, and this answer
        quotes it to you. Tell them of `manuscript-guard confidential`.""",
         "compare", {"json": True}, (
             Argument("old", "The version before.", needed=True, file=True, quoted=True),
             Argument("new", "The revised version.", needed=True, file=True, quoted=True),
             Argument("response", "The authors' response letter: each passage it quotes is "
                      "looked for in both versions.", file=True, quoted=True)),
         gives=frozenset({kinds.PAPER})),
)  # fmt: skip

_WRITING = (
    Tool("build_document", "Build the Word document", """\
        Build the paper's document in its build folder, with every binding filled in: a Word
        document, or a PDF where the manuscript is LaTeX. It may write the co-authors' checking
        pages in checks/ too, and says so. The first build that is not `offline` downloads the
        filter that asks Zotero for the citations. The gates run first, and where one fails
        nothing is built and the answer says why.""",
         "build", {}, (
             Argument("offline", "Format the citations from references.bib, where Zotero is not "
                      "running.", bool),),
         writes=True, written=DOCUMENT, asks_the_web=True),
    Tool("gather_sources", "Copy the cited works into the paper's folder", """\
        Copy each cited work's PDF or saved page from the person's Zotero into
        literature/sources/, and list the works with no copy. It writes over no file it did not
        write.""",
         "sync-sources", {}, (
             Argument("from_the_web", "Also look on the web for each work Zotero has no copy of. "
                      "It sends the work's DOI, PMCID or arXiv identifier to OpenAlex, Europe "
                      "PMC, arXiv, Crossref and the publisher, downloads the copy they point to, "
                      "and asks the web address its entry gives, or the Wayback Machine for it. "
                      "Ask the person first.", bool, option="no_fetch", turned=True),
             Argument("dry_run", "Say what would be copied, and copy nothing.", bool)),
         writes=True, written=SOURCES, asks_the_web=True,
         gives=frozenset({kinds.REFERENCES, kinds.PASSAGES})),
)  # fmt: skip

_RECORDING = (
    Tool("record_value", "Record a value of a cited work", """\
        Record a number taken from a cited work, with the quotation that states it, in
        literature/ledger.yaml. Nothing is written, and the answer says why, where the quotation
        is not in the stored copy of the work or does not state the value: gather_sources
        stores the copies. A value a person read in a source nobody can store is theirs to
        record.""",
         "record", {"kind": "value"}, (
             Argument("key", "The value's name, in lower case with dots, such as "
                      "smith2020.prevalence: the manuscript binds it as "
                      "{{lit.smith2020.prevalence}}.", needed=True),
             Argument("value", "The number, such as 12.4, or the words.", needed=True,
                      copied=True),
             CITEKEY,
             LOCATOR,
             Argument("quote", "The words of the stored copy that state the value and say what "
                      "it is of, copied and never retyped or put together.", needed=True,
                      copied=True),
             Argument("display", "How it is printed, such as '41 200' for 41200, where not as "
                      "`value` has it.", copied=True),
             Argument("unit", copied=True),
             Argument("row", "Where the quote is a table's row, the row's label.", copied=True),
             Argument("column", "And the heading of the value's column.", copied=True),
             Argument("abstract_only", "The stored copy is the work's abstract alone. Look: the "
                      "answer says which of the two was recorded.", bool)),
         writes=True, written=VALUES, gives=frozenset({kinds.REFERENCES, kinds.PASSAGES})),
    Tool("record_passage", "Record the passage that supports a sentence", """\
        Record the passage of a cited work that supports a sentence citing it, in
        literature/passages.yaml. Nothing is written, and the answer says why, where the passage
        is not in the stored copy or the manuscript has no such sentence citing the work.
        Whether it supports the sentence is judged by a person, not here. list_passages with
        `missing` gives the sentences that have none.""",
         "record", {"kind": "passage"}, (
             Argument("sentence", "The citing sentence, as list_passages gives it.", needed=True,
                      copied=True),
             CITEKEY,
             Argument("passage", "The words of the stored copy that support the sentence, "
                      "copied; [...] marks words left out.", needed=True, copied=True),
             LOCATOR),
         writes=True, written=PASSAGES,
         gives=frozenset({kinds.PAPER, kinds.REFERENCES, kinds.PASSAGES})),
)  # fmt: skip

TOOLS: dict[str, Tool] = {
    tool.name: tool for tool in (*_READING, *_OF_OTHER_PAPERS, *_WRITING, *_RECORDING)
}


def not_taken(tool: Tool, given: dict[str, Any]) -> str | None:
    """What is said of a call that gives a name `tool` has no argument of, or None. A misspelled
    `dry-run`, left out in silence, would write what it was asked only to tell."""
    said = {name for name, value in given.items() if value is not None}
    wrong = sorted(said - {one.name for one in tool.arguments})
    return f"{tool.name} takes no {', '.join(wrong)}" if wrong else None


def values(
    tool: Tool, folder: Folder, given: dict[str, Any], *, of_the_text: bool = False
) -> dict[str, Any]:
    """The command's values for a call: the fixed ones, and those `given` as the tool's
    arguments say, each path held to the folder. What is None was not given.

    `explain`, `compare` and `audit` quote whatever file they are handed, a table of patients too.
    `explain` says how the paper's own numbers are read, so an agent gives it a file of the paper's
    text, or of the copy a round records the journal received, and no other (Basile, 2026-12-28).
    The two others are asked about papers that stand anywhere in the folder. A caller that sends the
    answer to a model's provider asks for `of_the_text`, which holds them to the same."""
    from jsonschema import Draft202012Validator

    folder.holds_its_paper()
    folder.keeps(tool.written)
    if refused := not_taken(tool, given):
        raise ValueError(refused)
    given = {name: value for name, value in given.items() if value is not None}
    for wrong in Draft202012Validator(tool.schema()).iter_errors(given):
        where = f"{wrong.path[0]}: " if wrong.path else ""
        raise ValueError(f"{tool.name}: {where}{wrong.message}")
    said = {}
    for one in tool.arguments:
        if one.turned:
            said[one.sets] = not given.get(one.name, False)
        elif one.name in given:
            said[one.sets] = _as_taken(one, given[one.name], folder)
            if one.of_the_text or (of_the_text and one.quoted):
                _is_text(one, said[one.sets], folder)
    return {**said, **tool.fixed}


def _as_taken(one: Argument, value: Any, folder: Folder) -> Any:
    """`value` as the command takes it, once its paths and its first letters are looked at."""
    if one.kind is bool:
        return value
    texts = [value] if one.kind is str else value
    if one.file:
        texts = [folder.inside(text) for text in texts]
    if not one.copied and any(text.startswith("-") for text in texts):
        raise ValueError(f"{one.name} may not open with `-`")
    return texts[0] if one.kind is str else texts


def _is_text(one: Argument, value: Any, folder: Folder) -> None:
    """`Outside` where a file is none the paper's text is made of, or was when it was sent, and
    where the paper cannot be read, so that nothing is known to be its text."""
    from manuscript_guard.agent_tools.text import quotable

    names = [value] if one.kind is str else value
    try:
        may = quotable(load_project(folder.root)[0])
    except ContractError as unread:
        raise Outside(f"{', '.join(names)} is not known to be a file of the paper's text: "
                      f"{unread}") from None  # fmt: skip
    for name in names:
        if os.path.realpath(folder.root / name) not in may:
            raise Outside(f"{name} is no file of the paper's text, nor of the copy a round of "
                          "review keeps of what was sent")  # fmt: skip
