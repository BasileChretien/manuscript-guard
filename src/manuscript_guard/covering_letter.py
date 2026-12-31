"""The covering letter to a journal: a text of the project, one for each journal.

`covering-letters/<journal>.md` is the letter that goes with the first submission to a journal, and
`<journal>-round-<n>.md` the one that goes with its revision, so that a paper sent on carries no
other editor's name, and the letter an editor has stays as it was sent.

**The engine writes what is on record and nothing else.** `covering-letter --begin` puts down the
journal, the title, the article type, the earlier papers this one overlaps with, the
confirmations a journal asks for and who corresponds, and leaves a marked gap where only the authors
can speak: what the paper reports, and why this journal. A first draft of those would read as one.

**It is read as the paper is** (`gates/covering_letter.py`): a number in it is bound to its source,
and a gap left in it stops the submission. It is no part of the paper, and counts in none of its
limits.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from manuscript_guard.contracts._schema import ContractError, read_structured
from manuscript_guard.contracts.project import Project

if TYPE_CHECKING:
    from manuscript_guard.literature.related import Output

FOLDER = "covering-letters"
#: What a journal's own name for its profile has to be for a file to be named after it: no part of
#: a path, and nothing Windows refuses in a name.
_REFUSED = r"\\/:*?\"<>|\x00-\x1f"
_FILE_NAME = re.compile(rf"[^\s.{_REFUSED}](?:[^{_REFUSED}]*[^\s.{_REFUSED}])?")
#: A rule of the journal's page that is about this letter, by its words.
_ABOUT_IT = re.compile(r"\bcover(?:ing)?[\s-]+letters?\b", re.IGNORECASE)
_A_KEY = re.compile(r"\w(?:[\w:.-]*\w)?")

#: What each gap asks for. `[TO BE WRITTEN: ...]` is a marker G6 finds wherever it stands.
NAME = "the journal's name, as it prints it"
REPORTS = ("what the paper reports, in two sentences that an editor who is no specialist can "
           "act on; the editor has the abstract, so do not repeat it")  # fmt: skip
WHY = ("why this journal: a paper it published that this one speaks to, or the readers the finding "
       "matters to")  # fmt: skip
NUMBERED = "the number the journal gave the manuscript"
CHANGED = "what changed most since the version the reviewers read, in two sentences"
SIGNED = "the corresponding author's name, affiliation and e-mail address"

_OTHER = "an earlier output"
_KINDS = {"abstract": "an abstract", "preprint": "a preprint", "article": "an article",
          "protocol": "a protocol", "thesis": "a thesis", "report": "a report"}  # fmt: skip
#: The words that say an earlier output is meant, and not the paper the letter is of, for the kinds
#: that have some: a paper has an abstract, and is an article.
_NEVER_THE_PAPER = {"preprint": r"\bpre-?prints?\b|rxiv\b", "protocol": r"\bprotocols?\b",
                    "thesis": r"\b(?:thesis|dissertation)\b"}  # fmt: skip
#: Before the paper's own abstract: "a manuscript with an abstract and three tables".
_HAS_ONE = re.compile(r"\b(?:manuscript|paper|article|submission|text|file)s? with \Z")
#: What says of an output, in its sentence, that it came before the paper.
_BEFORE_IT = re.compile(r"\b(?:overlap\w*|earlier|already|before|previous\w*|given|presented|shown"
                        r"|published|posted|printed|appeared)\b")  # fmt: skip
#: The kinds the paper itself may be called by: "We submit an article: ..." names no earlier one.
_THE_PAPER_TOO = ("article", "report")
#: What parts a letter: a line with nothing on it, and the mark or the number a point of a list
#: begins with.
_POINT = r"[ \t]*(?:[-*+]|\d{1,2}[.)])[ \t]+"
_PARTS = re.compile(rf"\n[ \t]*\n(?:{_POINT})?|\n{_POINT}")
#: What a gap begins with, to the end of its brackets, or of its paragraph where they are gone.
_GAP = re.compile(r"(?:\[\s*TO\s+BE\s+WRITTEN\b|\bTO\s+BE\s+WRITTEN[ \t]*:)"
                  r"(?:[^\]\n]|\n(?![ \t]*\n))*\]?")  # fmt: skip


class NotBegun(Exception):
    """There is no letter to begin here. The message is for the author, and says what to do;
    `why` is what a program is told, one of `covering_told.ERRORS`."""

    def __init__(self, why: str, says: str) -> None:
        super().__init__(says)
        self.why = why


@dataclass(frozen=True)
class Letter:
    """The letter that goes with the next submission, whether or not it is written yet: its file,
    the journal by the name of its profile and by its own, and the round of revision, if any."""

    path: Path
    journal: str
    name: str | None
    article_type: str | None
    asks: tuple[tuple[str, str], ...]
    round: int | None

    def file(self, project: Project) -> str:
        return self.path.relative_to(project.root).as_posix()


def of(project: Project) -> Letter | None:
    """The letter of the next submission, or None where no journal is chosen or the journal is
    written in a way that names no file."""
    journal = project.target_journal
    if not isinstance(journal, str) or _FILE_NAME.fullmatch(journal) is None:
        return None
    profile = _profile(project, journal)
    name, kind = (_text(profile.get(key)) for key in ("name", "article_type"))
    number = _round(project, {one.casefold() for one in (journal, name) if one})
    file = f"{journal}.md" if number is None else f"{journal}-round-{number}.md"
    return Letter(project.root / FOLDER / file, journal, name, kind, tuple(_asks(profile)), number)


def _text(value: object) -> str | None:
    return " ".join(value.split()) or None if isinstance(value, str) else None


def _profile(project: Project, journal: str) -> dict[str, Any]:
    """What is recorded of the journal, nothing where it cannot be read: G4 says so."""
    from manuscript_guard.gates.journal import profile_path

    path = profile_path(project, journal)
    if path is None:
        return {}
    try:
        profile = read_structured(path)
    except ContractError:
        return {}
    return profile if isinstance(profile, dict) else {}


def _asks(profile: dict[str, Any]) -> Iterator[tuple[str, str]]:
    """The rules of the journal's page that are about the letter, which no check reads."""
    manual = profile.get("manual")
    for one in manual if isinstance(manual, list) else ():
        rule, quote = (_text(one.get(key)) if isinstance(one, dict) else None
                       for key in ("rule", "quote"))  # fmt: skip
        if rule and quote and (_ABOUT_IT.search(rule) or _ABOUT_IT.search(quote)):
            yield rule, quote


def _round(project: Project, names: set[str]) -> int | None:
    """The last round of revision opened for this journal. A round with another journal is of a
    paper this one has never seen."""
    from manuscript_guard.gates.revision import rounds

    last = None
    for number, path in rounds(project):
        try:
            said = read_structured(path)
        except ContractError:
            continue  # G13 says so
        if isinstance(said, dict) and str(said.get("journal")).strip().casefold() in names:
            last = number
    return last


# ------------------------------------------------------------------------------- begun


def begin(project: Project) -> Letter:
    """Write the letter of the next submission, begun. `NotBegun` where no journal is chosen, where
    its name can name no file, and where the letter is there: it is the authors' by then."""
    if not project.target_journal:
        raise NotBegun("no-journal", "paper.yaml names no journal, and a covering letter is to "
                       "one: choose it with `manuscript-guard set target_journal`")  # fmt: skip
    letter = of(project)
    if letter is None:
        raise NotBegun("no-file", f"no file can be named after {project.target_journal!r}, "
                       "`target_journal` in paper.yaml")  # fmt: skip
    text = begun(project, letter)
    letter.path.parent.mkdir(exist_ok=True)
    try:
        with letter.path.open("x", encoding="utf-8", newline="\n") as file:
            file.write(text)
    except FileExistsError:
        raise NotBegun("there", f"{letter.file(project)} is there already, and is yours to "
                       "change: nothing was written") from None  # fmt: skip
    return letter


def _gap(what: str) -> str:
    return f"[TO BE WRITTEN: {what}]"


def begun(project: Project, letter: Letter) -> str:
    """The letter as it is begun: what is on record, and a gap for the rest."""
    title = _text(project.paper.get("title")) or _gap("the title of the paper")
    earlier = overlapping(project)
    authors = _list(project.authors, "authors")
    parts = [f"To the editor of {letter.name or _gap(NAME)}", f"**Manuscript.** {title}"]
    if letter.round is not None:
        parts.append(f"**Manuscript number.** {_gap(NUMBERED)}")
    if letter.article_type:
        parts.append(f"**Article type.** {letter.article_type}")
    parts.append("Dear Editor,")
    if letter.round is None:
        parts += ["Please find our manuscript, submitted for publication in your journal."
                  if len(authors) != 1 else
                  "Please find my manuscript, submitted for publication in your journal.",
                  _gap(REPORTS), _gap(WHY)]  # fmt: skip
    else:
        parts += ["Please find the revised manuscript. The answers to the reviewers, point by "
                  "point, go with it.", _gap(CHANGED)]  # fmt: skip
    if earlier:
        parts += ["The paper overlaps with earlier work, declared here:",
                  "\n".join(f"- {_KINDS.get(one.kind, _OTHER)}: {_named(one)}"
                            for one in earlier)]  # fmt: skip
    parts += [_confirmed(bool(earlier), len(authors)), "Yours sincerely,",
              *(_signature(project, authors) or [_gap(SIGNED)])]  # fmt: skip
    return "\n\n".join(parts) + "\n"


def _confirmed(overlaps: bool, authors: int) -> str:
    """What a journal asks its authors to confirm. That each approved is held to `approvals/`,
    which `submit` reads beside the letter."""
    published = ("Apart from the work named above, this manuscript has not been published"
                 if overlaps else "This manuscript has not been published")  # fmt: skip
    said = f"{published}, and it is under consideration at no other journal."
    approved = " All the authors have read the manuscript and approved its submission."
    return said if authors == 1 else said + approved


def _named(output: Output) -> str:
    if output.citekey:
        return f"@{output.citekey}" if _A_KEY.fullmatch(output.citekey) else (
            f"@{{{output.citekey}}}")  # fmt: skip
    return f"“{_text(output.title)}”"


def _list(document: Any, name: str) -> list[dict[str, Any]]:
    found = document.get(name) if isinstance(document, dict) else None
    return [one for one in found if isinstance(one, dict)] if isinstance(found, list) else []


def _signature(project: Project, authors: list[dict[str, Any]]) -> list[str]:
    """Who corresponds, as the title page has them: the name, then the place and the addresses."""
    places = {one.get("id"): _text(one.get("text"))
              for one in _list(project.authors, "affiliations")}  # fmt: skip
    said = []
    for one in authors:
        if one.get("corresponding") is not True:
            continue
        name = " ".join(filter(None, (_text(one.get("given")), _text(one.get("family")))))
        said.append(", ".join([name, *(str(degree) for degree in one.get("degrees") or ())]))
        held = [places.get(place) for place in one.get("affiliations") or ()]
        orcid = f"ORCID {one['orcid']}" if one.get("orcid") else None
        said.append(". ".join(filter(None, (*held, _text(one.get("email")), orcid))))
    if said and len(authors) > 1:
        said.insert(0, "On behalf of all the authors,")
    return [one for one in said if one]


# ------------------------------------------------------------------------- held to the record


def overlapping(project: Project) -> list[Output]:
    """The earlier outputs an editor has to be told of. None where their record cannot be read,
    which G8 says."""
    from manuscript_guard.literature.related import load_related

    try:
        related, _report = load_related(project)
    except ContractError:
        return []
    return [one for one in related.outputs if one.overlaps] if related else []


def undeclared(project: Project, text: str) -> list[Output]:
    """Those the letter names neither by its citation nor by its title."""
    from manuscript_guard.titles import printed_setting

    ours = [title for one in (_text(project.paper.get("title")), printed_setting(project))
            if (title := folded(one or ""))]  # fmt: skip
    return [one for one in overlapping(project)
            if not (one.citekey and re.search(rf"@\{{?{re.escape(one.citekey)}(?![\w:-])", text))
            and not (one.title and _titled(one, text, ours))]  # fmt: skip


def _titled(output: Output, text: str, ours: list[str]) -> bool:
    """Whether the letter names an earlier output by its title. The letter gives the paper's own
    too, and a preprint has the same one, or a part of it: read there, it names the paper. What
    says that the earlier one is meant is then what it is, "a preprint: ...". A letter may call the
    paper an article: a paragraph or a point of a list has to begin so, "an article, published in
    May: ..."."""
    title = folded(output.title or "")
    said = folded(text)
    own = [found.span() for one in ours for found in re.finditer(re.escape(one), said)]
    if any(not any(start <= found.start() and found.end() <= end for start, end in own)
           for found in re.finditer(re.escape(title), said)):  # fmt: skip
        return True
    kind, says = _KINDS.get(output.kind, _OTHER), _NEVER_THE_PAPER.get(output.kind)
    begun = re.compile(rf"{re.escape(kind)}\b[^.:]{{0,120}}(?P<then>: )"
                       rf"(?P<point>(?:[-+]|\d{{1,2}}[.)]) )?{re.escape(title)}")  # fmt: skip
    for found in begun.finditer(said) if output.kind not in _THE_PAPER_TOO else ():
        near = max(0, found.start() - 400)
        begins = max(near, said.rfind(". ", near, found.start()))
        if _BEFORE_IT.search(said, begins, found.start("then")):
            return True
        # It is the paper in a list, "the manuscript and a protocol:", or with an abstract.
        its_own = output.kind == "abstract" and _HAS_ONE.search(said, begins, found.start())
        if not found["point"] and not its_own:
            return True
    return any(begun.match(part) or says and title in part
               and re.search(says, part.replace(title, " "))
               for part in map(folded, _PARTS.split("\n" + text)))  # fmt: skip


def folded(text: str) -> str:
    """Words to be looked for: one space between two, no case, and no mark of emphasis."""
    return " ".join(re.sub(r"[*_“”\"']", "", text.replace("’", "")).split()).casefold()


def as_read(text: str) -> str:
    """The letter without the remarks its authors wrote to one another in it, `<!-- ... -->`, which
    no editor is sent."""
    from manuscript_guard.text.masking import fenced_blocks, html_comments

    kept, at = [], 0
    for start, end in html_comments(text, fenced_blocks(text)):
        kept.append(text[at:start])
        at = end
    said = "".join([*kept, text[at:]])
    return re.sub(r"\n[ \t]*\n(?:[ \t]*\n)+", "\n\n", said) if kept else said


def gaps_begun(text: str) -> list[tuple[int, int]]:
    """Where the words a gap begins with still stand, whatever was written after them: G6's rule
    of a placeholder reads one no longer than a line or two, in its brackets."""
    return [found.span() for found in _GAP.finditer(text)]


def gap_in(text: str) -> str | None:
    """A gap left in the letter, on one line, or None."""
    from manuscript_guard.gates.writing import artefacts_in, load_rules

    left = [found.group(0) for rule, found in artefacts_in(load_rules(), text, manuscript=True)
            if rule["id"].startswith("placeholder")]  # fmt: skip
    left += [text[start:end] for start, end in gaps_begun(text)]
    return " ".join(left[0].split()) if left else None


def facts(project: Project, letter: Letter) -> list[str]:
    """What the letter repeats from the record: a number that stands in one of these is the
    record's own, as a postcode in an author's address is."""
    from manuscript_guard.titles import printed_setting

    people, places = (_list(project.authors, one) for one in ("authors", "affiliations"))
    said = [_text(project.paper.get("title")), printed_setting(project), letter.name,
            letter.article_type, *(_text(one.get("text")) for one in places),
            *(_text(one.get(key)) for one in people for key in ("email", "orcid")),
            *(_text(one.title) for one in overlapping(project))]  # fmt: skip
    # One that is all figures would let a result through wherever it is the same.
    return [one for one in dict.fromkeys(said) if one and re.search(r"[^\W\d_]{2}", one)]
