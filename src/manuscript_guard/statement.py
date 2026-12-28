"""The AI-use statement the build writes where the author places `{{statement.ai_use}}` (#805).

Part of the answer to a journal's question about AI tools is on file: the records of a model's
work name it and what it did, and `authors.yaml` declares under `ai_use` what no record shows
(`gates/ai_use.py`). On a real study (the bisphosphonates paper, 2026-11-26) an agent wrote the
statement by hand from them, and cited the toolkit by an entry somebody had made. The binding
prints it from the two, so that it says what they say whenever they change; the author places
it, and writes their own words in its place whenever they like. G4 holds either to the records.

The text states what is recorded and nothing else. Without a declaration under `ai_use` there is
no statement: the records alone say what the project's own tools did, and a reader would take
them for the whole (`Statement.why`).

It ends by citing the toolkit, `[@manuscript-guard]`, in the version that built the document:
the entry is `manuscript-guard cite`'s, which an offline build adds where nothing holds the key
(`software.py`).
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from manuscript_guard import __version__
from manuscript_guard.said import say

if TYPE_CHECKING:
    from manuscript_guard.contracts.project import Project

NAMESPACE = "statement"
KEY = "ai_use"
REF = f"{NAMESPACE}.{KEY}"
#: The key the toolkit is cited by.
SOFTWARE = "manuscript-guard"

#: What a use declared in `authors.yaml` was for, as a sentence says it.
_FOR = {
    "drafting": "drafting the text",
    "editing": "editing the text",
    "translation": "translation",
    "analysis-code": "writing analysis code",
    "literature": "work on the literature",
    "figures": "preparing figures",
}
#: Every purpose the authors' schema takes, in its order. `other` has no words of its own: what the
#: tool did says it.
PURPOSES = (*_FOR, "other")
NONE_USED = "The authors declare that no generative artificial intelligence tool was used."
#: What some journals ask the authors to confirm beside the tools and their purpose, Elsevier's
#: among them (2026). Printed only where they said it (`reviewed: true`), and of tools alone.
REVIEWED = ("The authors reviewed what these tools produced, edited it as needed, and take full "
            "responsibility for the content of the paper.")  # fmt: skip
TOOLKIT = (f"The numbers of the manuscript were bound to the analysis and to the sources cited "
           f"with {SOFTWARE}, version {__version__}")  # fmt: skip


@dataclass(frozen=True)
class Statement:
    """The statement's sentences, before the one that cites the toolkit; or why there is none."""

    sentences: tuple[str, ...] = ()
    why: str = ""

    @property
    def hint(self) -> str:
        """Why there is none, as the hint of a binding that prints nothing says it."""
        return self.why

    @property
    def plain(self) -> str:
        """As a reader of words has it: the citation left out."""
        return " ".join((*self.sentences, f"{TOOLKIT}."))

    @property
    def markdown(self) -> str:
        """As the build writes it into the Markdown, what the authors typed as text."""
        said = [_as_text(sentence) for sentence in self.sentences]
        return " ".join((*said, f"{TOOLKIT} [@{SOFTWARE}]."))


#: What Markdown reads as more than itself inside a line. An apostrophe, a quotation mark, two
#: hyphens and three full stops are left: pandoc's typography is the manuscript's.
_MARKUP = frozenset("\\`*_{}[]<>#$~^|!&")
#: An `@` by its name: an escaped one is text to pandoc and still a citation to what reads
#: citations from the text (`zotero.find_citations`; round 1 of #893), and by its number it
#: holds digits the LaTeX written from the Markdown has not (round 2).
_AT = "&commat;"


def _as_text(sentence: str) -> str:
    return "".join(_AT if one == "@" else f"\\{one}" if one in _MARKUP else one
                   for one in sentence)  # fmt: skip


def _words(value: object) -> str:
    return " ".join(str(value).split()) if isinstance(value, str) else ""


def _tool(name: str, provider: str | None) -> str:
    return f"{name} ({provider})" if provider else name


def _listed(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}"


def _declared(use: dict[str, Any]) -> str | None:
    tool, what = _words(use.get("tool")), _words(use.get("what")).rstrip(".;, ")
    if not tool or not what:
        return None
    named = _tool(tool, _words(use.get("provider")) or None)
    purpose = _FOR.get(str(use.get("purpose")))
    used = f"was used for {purpose}" if purpose else "was used"
    return f"{named} {used}: {what}."


def for_what(talks: list) -> str:
    """What the accepted changes of these conversations with the writing assistant were for
    (`ai_use_record.Assisted`), each once; and empty where none was accepted."""
    wanted = {purpose for one in talks for purpose in one.purposes}
    said = [words for purpose, words in _FOR.items() if purpose in wanted]
    return _listed(said) if said else ""


def _recorded(works: list) -> list[str]:
    """One sentence for each model on record: what its records say it did."""
    from manuscript_guard.gates.ai_use import ASSISTED, models

    sentences = []
    for model in models(works):
        mine = [
            work for work in works if work.record in model.sources
            and (work.model in model.spellings or work.reported in model.spellings)
        ]  # fmt: skip
        did = list(dict.fromkeys(work.did for work in mine if work.assisted is None))
        talks = [work.assisted for work in mine if work.assisted is not None]
        if talks:
            # Once for all of them, and last, since it holds an "and" of its own.
            purposes = for_what(talks)
            did.append(f"{ASSISTED}, for {purposes}" if purposes
                       else f"{ASSISTED}, with none of its text accepted")  # fmt: skip
        named = _tool(model.shown, model.provider)
        sentences.append(f"The project's records show that {named} {_listed(did)}.")
    return sentences


def ai_use_statement(project: Project) -> Statement:
    """The statement the project's records and the authors' declaration make."""
    from manuscript_guard.gates.ai_use import (
        damage,
        damaged,
        declaration,
        mend,
        model_work,
        unread,
    )

    for found in damaged(project):
        # Half a record reads as one of less, and the statement would leave out the rest.
        return Statement(why=say("{damage}. To mend it: {mend}", damage=damage(project, found),
                                 mend=mend(found)))  # fmt: skip
    block = declaration(project)
    if block is None or not isinstance(block.get("uses"), list):
        if unread(project):
            return Statement(why=say(
                "what authors.yaml has under `ai_use` is not in the form of a declaration, so "
                "nothing is stated for the authors: one of them declares it, with "
                "`manuscript-guard declare ai-use`, each use with its tool, its purpose and what "
                "it did, or, with `--none`, that the records are the whole of it (`uses: []`)"
            ))  # fmt: skip
        return Statement(why=say(
            "authors.yaml declares nothing under `ai_use`: an author declares, with "
            "`manuscript-guard declare ai-use`, what an AI tool did that no record shows, or, "
            "with `--none`, that the records are the whole of it (`uses: []`); nothing is stated "
            "for the authors"
        ))  # fmt: skip
    sentences = [_declared(use) for use in block["uses"] if isinstance(use, dict)]
    if len(sentences) != len(block["uses"]) or None in sentences:
        # Left out, it would be a tool the paper does not say; and with no other, the statement
        # would say that none was used (round 1 of #893).
        return Statement(why=say(
            "a use authors.yaml declares under `ai_use` names no tool, or says in `what` nothing "
            "of what it did: say both, and the statement is made"
        ))  # fmt: skip
    said = [*(sentence for sentence in sentences if sentence), *_recorded(model_work(project))]
    if said and block.get("reviewed") is True:
        said.append(REVIEWED)
    return Statement(tuple(said) or (NONE_USED,))


def placed(project: Project) -> bool:
    """Whether a file of the manuscript binds the statement: a binding in a comment prints
    nothing (round 2 of #893). A `.tex` no document inputs is a file of it, and is warned of."""
    return next(placed_in(project), None) is not None


def placed_in(project: Project) -> Iterator[Path]:
    """Each file of the manuscript that binds the statement, as `placed` reads it."""
    from manuscript_guard.contracts import ContractError
    from manuscript_guard.text.reader import bound_files

    if not _named(project):
        return
    try:
        for one in bound_files(project):
            if any(found.ref == REF for found in one.placeholders):
                yield one.path
    except ContractError:  # a file that cannot be read: G0 says why
        return


def _named(project: Project) -> bool:
    """Whether a file of the manuscript names the binding, wherever in it: read as bytes, so
    that a project that names none pays for no record."""
    folder = project.path("manuscript")
    if not folder.is_dir():
        return False
    wanted = REF.encode()
    for path in folder.rglob("*"):
        # An author's package prints what it binds as a `.tex` file does.
        if path.suffix.lower() in (".md", ".tex", ".sty"):
            try:
                if wanted in path.read_bytes():
                    return True
            except OSError:  # a folder by that name, a file held open: the gates say it
                continue
    return False


def value_of(project: Project):
    """The statement as a value of the namespace, and None where none can be made."""
    from manuscript_guard.contracts.values import STATEMENT, Value

    said = ai_use_statement(project)
    if said.why:
        return None
    return Value(key=KEY, value=said.plain, display=said.markdown, origin=STATEMENT, label=True,
                 source=_authors(project))  # fmt: skip


def said_by(project: Project) -> str | None:
    """What the statement says of the project, where a file places it: the sentences without the
    one that names the toolkit's version, which says nothing of the paper. For the digest of
    what a built document says (`gates.review.document_digest`)."""
    if not placed(project):
        return None
    made = ai_use_statement(project)
    return made.why or " ".join(made.sentences)


def _authors(project: Project) -> Path:
    return project.root / "authors.yaml"


def printed_in(project: Project, text: str) -> str:
    """`text` with the binding as a reader of words has it, where it is there and prints."""
    from manuscript_guard.text.placeholders import substitute

    if REF not in text:
        return text
    said = ai_use_statement(project)
    return text if said.why else substitute(text, {REF: said.plain})


def in_latex(display: str) -> tuple[str, str]:
    """The display's text, for LaTeX's own spelling of it, and what cites the toolkit after it."""
    text = display.removesuffix(f" [@{SOFTWARE}].")
    return "".join(_unescaped(text)), f"~\\cite{{{SOFTWARE}}}."


def _unescaped(text: str):
    at = 0
    while at < len(text):
        if text.startswith(_AT, at):
            yield "@"
            at += len(_AT)
            continue
        if text[at] == "\\" and at + 1 < len(text) and text[at + 1] in _MARKUP:
            at += 1
        yield text[at]
        at += 1
