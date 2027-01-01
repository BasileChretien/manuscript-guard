"""Whether a reporting checklist's answer quotes words the manuscript has where it says (G5).

An item's `where:` names a heading, and any manuscript has a Methods. In the IICARus trial
(Hair, Macleod and Sena, Res Integr Peer Rev 2019;4:12), asking authors to complete the ARRIVE
checklist changed nothing: of 1,689 manuscripts randomised, none of those accepted for
publication (762) met the checklist in full, in either arm. The completed checklist is not
the reporting; the sentence is. So an item may carry `quote:`, the
sentence (or a part of one) that addresses it, and the gate holds the quote to the manuscript.
A person or an agent names the sentence; this module only says whether it is there.

**Where it is looked for.** Under each heading `where` names, as G5 has always matched a
heading against `where` (`reporting._points_somewhere_real`): that heading's section,
subsections included, in the main text or the supplement, each its files joined as the build
prints them (`documents`). Where `where` names a table or a
figure ("Table 1", "Figure S2", "eTable 1"), in that display's caption as well: a legend typed
as a paragraph that opens with the display's pointer, as G2 reads one (`opening_pointer`), and
an emitted table's caption, numbered as the build numbers it (`display_numbers`). Where
`where` is "Title" or "the title" (`names_title`), in the title the document prints as well:
READUS-PV's items 1a and 1b are addressed there, and on the bisphosphonates paper
(2026-11-25) they pointed at no heading. For a Markdown manuscript that is `paper.yaml`'s
`title` alone. Its `short_title` prints too, as a subtitle under the title in the Word build
and as the running title in the submission, but an item addressed in the title is addressed
in the title, so its quote is the title's (rounds 2 and 3 of #813). For a LaTeX one, the one
`\\title{}` of the main text TeX reads, a `\\title` being defined setting none, as the
reader prints the body, its notes left out (`latex.printed.printed_titles`), and
`paper.yaml`'s title only where no file sets one (round 1). Where TeX reads several, in two
files or in a conditional's two branches, which prints cannot be told: no title is read,
and G5 names where each stands (`Manuscript.title_places`). The title is read after the
sections and captions, so that a quote it shares with a section is said to stand in the
section first.

**How it is found.** As a review finding's quote is found in the manuscript
(`anchoring.stands`), which is as G7 finds a passage in a work's source
(`gates.quotations.words_in`): typography, white space and case folded, as whole words, piece
by piece in order where words are left out, Markdown's marks of emphasis and code out of both
sides. Each section is read twice: as written, its bindings as the author typed them
(`{{results.x}}`), and as the build prints it, each value binding its display and each anchor
nothing (`figure_alt.printed_alt`), since an author often copies the sentence from the built
.docx. A quote matches one reading or the other, not a mixture of the two. A comment prints
nothing, and is no part of either.

A quote holds `QUOTE_WORDS` words or more: a word or two is found in any paper.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from manuscript_guard.anchoring import QUOTE_WORDS, _written, plain, words
from manuscript_guard.gates.figure_alt import printed_alt
from manuscript_guard.gates.numbers import SUPPLEMENTARY, printed_order, source_files
from manuscript_guard.gates.pointers import _POINTER, TABLE, _kind
from manuscript_guard.gates.quotations import words_in
from manuscript_guard.literature.sources import normalise
from manuscript_guard.said import say
from manuscript_guard.text.masking import blank_comments, without_front_matter
from manuscript_guard.text.sections import split_sections

__all__ = [
    "QUOTE_WORDS", "TITLE_SHOWN", "Caption", "Manuscript", "Placed", "captions", "display_named",
    "names_title", "of_project", "read", "typed_legends",
]  # fmt: skip

#: What may close a `where` that names a display, "Table 1." or "Figure 2:".
_CLOSING = " .:;,"
#: What `where` says, case aside, of an item addressed in the paper's title.
_TITLE_WHERE = frozenset({"title", "the title"})
#: How an answer that is written for the author says it.
PAPER_TITLE = "Title"
#: How a finding names the paper's title, where a quote is looked for or stands.
TITLE_SHOWN = say("the title in paper.yaml")


@dataclass(frozen=True)
class Caption:
    """A display's caption, and the display it is of: its kind, its document, its number."""

    kind: str
    supplementary: bool
    number: int
    text: str

    @property
    def label(self) -> str:
        kind = "Table" if self.kind == TABLE else "Figure"
        return f"{kind} {'S' * self.supplementary}{self.number}"


@dataclass(frozen=True)
class _Part:
    """A stretch a quote may stand in: a section, under its heading's title, a caption, or
    the paper's title (`paper_title`). Each text is folded as printed and as written: its
    own, and with its subsections."""

    title: str
    caption: tuple[str, bool, int] | None
    own: tuple[str, str]
    enclosed: tuple[str, str]
    paper_title: bool = False
    #: How a finding names the paper's title: where it was read from.
    named: str = TITLE_SHOWN

    @property
    def shown(self) -> str:
        if self.paper_title:
            return self.named
        if self.caption is not None:
            kind, supplementary, number = self.caption
            return say("the caption of {display}",
                       display=Caption(kind, supplementary, number, "").label)  # fmt: skip
        return repr(self.title) if self.title else say("the text before the first heading")

    @property
    def where(self) -> str:
        """What an answer's `where` says to name it; nothing before the first heading."""
        if self.paper_title:
            return PAPER_TITLE
        return Caption(*self.caption, "").label if self.caption is not None else self.title


@dataclass(frozen=True)
class Placed:
    """Where a quote was looked for and whether it stands there; where it stands instead,
    and whether the first of those is the paper's title, which no section holds then."""

    under: bool
    searched: tuple[str, ...]
    elsewhere: tuple[str, ...]
    in_title: bool = False


def display_named(where: str) -> tuple[str, bool, int] | None:
    """The display `where` names, whole, as G2 reads a pointer: "Table 1", "Figure S2",
    "Supplementary Table 3", "eFigure 1", a closing stop aside; None for anything else."""
    stripped = where.strip().rstrip(_CLOSING)
    found = _POINTER.match(stripped)
    if found is None or found.end() != len(stripped) or found["rest"]:
        return None
    supplementary = bool(found["supp"] or found["e"] or found["after"] or found["s0"])
    return _kind(found["kind"]), supplementary, int(found["n0"])


def names_title(where: str) -> bool:
    """Whether `where` says the item is addressed in the paper's title: "Title" or "the
    title", case, white space and a closing stop aside. "Title and abstract" goes on naming
    the Abstract, as a heading is matched (`_names`)."""
    return " ".join(where.strip().rstrip(_CLOSING).lower().split()) in _TITLE_WHERE


def _names(where: str, title: str) -> bool:
    """Whether `where` names the heading `title`, as G5 matches a heading to an answer."""
    lowered, heading = where.lower(), title.lower()
    return bool(heading) and (heading in lowered or lowered in heading)


def _folded(written: str, namespace: Mapping[str, object]) -> tuple[str, str]:
    """`written` as printed and as written, each folded as `anchoring.read_of` folds a text."""
    printed = printed_alt(written, namespace)  # type: ignore[arg-type]
    return normalise(plain(printed)).lower(), normalise(_written(written)).lower()


def _stands(quote: str, read: tuple[str, str]) -> bool:
    printed, written = read
    return words_in(printed, plain(quote)) or words_in(written, _written(quote))


@dataclass(frozen=True)
class Manuscript:
    """The manuscript's sections and captions, as a checklist's quotes are looked for; and,
    where a LaTeX manuscript sets several `\\title`s TeX reads, where each stands ("main.tex
    line 3"), no title being read then."""

    parts: tuple[_Part, ...]
    title_places: tuple[str, ...] = ()

    def names_display(self, where: str) -> bool:
        """Whether `where` names a display with a caption read here."""
        named = display_named(where)
        return named is not None and any(part.caption == named for part in self.parts)

    def _named(self, where: str) -> list[_Part]:
        display, title = display_named(where), names_title(where)
        # A heading titled "Title" is named as before, beside the paper's title.
        return [part for part in self.parts
                if (part.paper_title and title)
                or (part.caption is None and not part.paper_title and _names(where, part.title))
                or (part.caption is not None and part.caption == display)]  # fmt: skip

    def judged(self, quote: str | None, where: str) -> Placed | None:
        """`place`, or None where `quote` is no quote: none, or fewer than `QUOTE_WORDS`
        words, which are found in any paper."""
        quote = (quote or "").strip()
        if words(quote) < QUOTE_WORDS:
            return None
        return self.place(quote, where)

    def places(self, quote: str) -> tuple[str, ...]:
        """What `where` would say of each place `quote` stands in: the sections and captions whose
        own text holds it, or else, for one that runs on into a subsection, the smallest section
        that holds it whole."""
        own = [part.where for part in self.parts if _stands(quote, part.own)]
        if own:
            return tuple(dict.fromkeys(own))
        whole = [part for part in self.parts if _stands(quote, part.enclosed)]
        return (min(whole, key=lambda part: len(part.enclosed[0])).where,) if whole else ()

    def place(self, quote: str, where: str) -> Placed:
        """Whether `quote` stands under what `where` names; and if not, where it does: the
        sections whose own text holds it, else those that hold it with their subsections."""
        named = self._named(where)
        searched = tuple(dict.fromkeys(part.shown for part in named))
        if any(_stands(quote, part.enclosed) for part in named):
            return Placed(True, searched, ())
        own = [part for part in self.parts if _stands(quote, part.own)]
        found = own or [part for part in self.parts if _stands(quote, part.enclosed)]
        return Placed(False, searched, tuple(dict.fromkeys(part.shown for part in found)),
                      bool(found) and found[0].paper_title)  # fmt: skip


def _sections(text: str, namespace: Mapping[str, object]) -> Iterable[_Part]:
    for section in split_sections(text):
        yield _Part(section.title, None, _folded(section.body, namespace),
                    _folded(section.enclosed, namespace))  # fmt: skip


def _prepared(text: str) -> str:
    """A Markdown file as it prints: its comments blank and its front matter left out."""
    return without_front_matter(blank_comments(text.replace("\r\n", "\n")))


def documents(files: Mapping[str, str]) -> list[str]:
    """The main text and the supplement, each the Markdown `files` of it, named by their path
    under the manuscript folder, joined in the order the build prints them (`printed_order`:
    `main.md` first and the rest by name), so that a section carries on into the next file
    as it does in the document (round 1 of #651); each file's comments and front matter out."""
    by_path = {Path(name): text for name, text in files.items()}
    out = []
    for supplementary in (False, True):
        paths = [path for path in by_path
                 if (len(path.parts) > 1 and path.parts[0] == SUPPLEMENTARY) == supplementary]
        out.append("\n\n".join(_prepared(by_path[path])
                               for path in printed_order(paths, supplementary=supplementary)))
    return out  # fmt: skip


def read(
    texts: Sequence[str],
    namespace: Mapping[str, object],
    captions: Iterable[Caption] = (),
    title: str | None = None,
    title_named: str = TITLE_SHOWN,
) -> Manuscript:
    """The manuscript `texts`, each a document as it prints in Markdown, the main text and
    the supplement (`documents`, or a LaTeX manuscript's `printed_document`), the `captions`
    of its displays and its `title` as the document prints it, named `title_named` where a
    finding says where a quote stands, read for quotes. `namespace` gives each value
    binding's display, as `load_namespace` does. The title comes last, so that a quote a
    section holds as well is said to stand in the section first."""
    parts = [part for text in texts for part in _sections(text, namespace)]
    for caption in captions:
        folded = _folded(caption.text, namespace)
        parts.append(_Part("", (caption.kind, caption.supplementary, caption.number), folded,
                           folded))  # fmt: skip
    if title and title.strip():
        parts.append(_title_part(title, namespace, title_named))
    return Manuscript(tuple(parts))


def _title_part(title: str, namespace: Mapping[str, object], named: str = TITLE_SHOWN) -> _Part:
    """The paper's title as a part a quote may stand in, folded as a section is."""
    folded = _folded(title, namespace)
    return _Part("", None, folded, folded, paper_title=True, named=named)


def _yaml_title(project) -> str | None:
    """`paper.yaml`'s title, which the build prints as the title. Not the short title, which
    the Word build prints as a subtitle under it and the submission as the running title: an
    item addressed in the title is addressed in the title alone (rounds 2 and 3 of #813)."""
    said = project.paper.get("title")
    return said if isinstance(said, str) and said.strip() else None


def of_project(project, namespace: Mapping[str, object] | None, results) -> Manuscript:
    """A project's manuscript read for quotes: the main text and the supplement, each its
    Markdown files joined as the build prints them, with the captions of the displays it
    places; or a LaTeX manuscript's two documents as they print in Markdown, as G5 reads its
    headings (step 8). With the title the document prints: paper.yaml's for Markdown, and for
    LaTeX the one `\\title{}` of the main text TeX reads, or paper.yaml's title where no file
    sets one (round 1 of #813); where TeX reads several, none, and where each stands (round
    2). The values are loaded where `namespace` or `results` is not given."""
    from manuscript_guard.text.reader import LATEX, manuscript_format

    if namespace is None or results is None:
        from manuscript_guard.contracts import load_namespace

        loaded, found, _literature, _report = load_namespace(project)
        namespace = loaded if namespace is None else namespace
        results = found if results is None else results
    folder = project.path("manuscript")
    if manuscript_format(folder) == LATEX:
        from manuscript_guard.text.latex.printed import printed_document, printed_titles

        typed = printed_titles(folder)
        title, named, places = _yaml_title(project), TITLE_SHOWN, ()
        if len(typed) == 1:
            title, named = typed[0].text, f"the \\title in {typed[0].path}"
        elif typed:
            title, places = None, tuple(f"{one.path} line {one.line}" for one in typed)
        manuscript = read([printed_document(folder, supplementary=part, quoting=True)
                           for part in (False, True)], namespace, title=title,
                          title_named=named)  # fmt: skip
        return replace(manuscript, title_places=places)
    from manuscript_guard.contracts._schema import read_text

    texts = documents({path.relative_to(folder).as_posix(): read_text(path)
                       for path in source_files(folder)})  # fmt: skip
    return read(texts, namespace, captions(project, texts, results), _yaml_title(project))


def captions(project, texts: Sequence[str], results) -> list[Caption]:
    """The captions of a Markdown manuscript's displays, as G2 finds them: each legend typed
    as a paragraph that opens with its display's pointer ("Figure 1. ..."), and each emitted
    table's caption, under the number the build gives the one table it places."""
    from manuscript_guard.gates.pointers import display_numbers

    found = typed_legends(texts)
    numbers = display_numbers(project)
    for (kind, key), displays in numbers.placed.items():
        table = results.tables.get(key) if kind == TABLE else None
        if table is None or not table.caption or len(displays) != 1:
            continue
        if numbers.uncounted(displays[0].supplementary, kind):
            continue
        found.append(Caption(kind, displays[0].supplementary, displays[0].number, table.caption))
    return found


def typed_legends(texts: Sequence[str]) -> list[Caption]:
    """Each legend of the Markdown `texts` typed as a paragraph that opens with the pointer
    to its display, "Figure 1. ..." or "**Table 2.** ...": found as G14 finds a legend
    (`glossary.markdown_captions`) and named as G2 reads a caption's pointer
    (`pointers.opening_pointer`); a comment is none."""
    from manuscript_guard.gates.glossary import markdown_captions
    from manuscript_guard.gates.pointers import opening_pointer

    found = []
    for text in texts:
        shown = blank_comments(text)
        for start, end in markdown_captions(shown):
            legend = shown[start:end].strip()
            pointer = opening_pointer(legend)
            named = display_named(pointer.group()) if pointer is not None else None
            if named is not None:
                found.append(Caption(*named, legend))
    return found

