"""The response letter: its parts, and the letter made of them in Markdown and as a Word document.

The reviewers' words are the journal's. In Word they are set as they were written, and nothing in
them is read as Markdown, HTML or a formula: "p<0.05 *in both*" and "[see 12]" are what a reviewer
typed, and a picture they name is none of ours to fetch. The answers are Markdown, as the
manuscript is. What pandoc takes for its own there and leaves out of a Word file, a LaTeX command or
"<LOD and >", is printed as it was typed.

A letter that is not ready says so in itself, at its head and beside each point, since the file may
be sent on by someone who never saw what the command printed.

It is held to what a built paper is: under blind review it names none of the authors, and it holds
nothing its reader does not see.

A citation prints its authors and its year, whatever the journal's style, and the letter ends with
the works it cites. A number would be the letter's own count, and the paper gives the same work
another.
"""

from __future__ import annotations

import json
import re
import tempfile
import zipfile
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import Report

NAME = "response-to-reviewers"
DOCUMENT = f"{NAME}.docx"
TITLE = "Response to reviewers"
THANKS = ("We thank the reviewers for their comments. Each point is answered below, with what "
          "changed in the manuscript.")  # fmt: skip
WORKS = "Works cited in this letter"
UNANSWERED, REFUSED = "Not answered yet.", "The check refuses this answer."

#: What a part of the letter is. `COMMENT` is the reviewer's; `ANSWER` and `CLAIM` are the
#: authors', in Markdown; `NONE` stands where an answer is missing; `MARK` is said in Word alone.
ROUND, OPENING, REVIEWER, COMMENT, ANSWER, NONE, CLAIM, MARK = (
    "round", "opening", "reviewer", "comment", "answer", "none", "claim", "mark",
)  # fmt: skip

NOT_MADE = "We have not made this change:"


@dataclass(frozen=True)
class Part:
    """One part of the letter; `name` is the point's, of a comment."""

    kind: str
    text: str
    name: str = ""


#: Which points are refused: the round, the reviewer, and which of that reviewer's points it is.
Place = tuple[int, str, int]


def parts(project: Project, refused: frozenset[Place] = frozenset()) -> list[Part] | None:
    """The letter's parts in order, over every round, or None where there is no round. The
    authors' words have every binding filled in, as the manuscript prints them."""
    from manuscript_guard.contracts._schema import read_structured
    from manuscript_guard.gates.revision import displays, rounds
    from manuscript_guard.text.placeholders import substitute

    found = rounds(project)
    if not found:
        return None
    rendered = displays(project)

    def filled(text: object) -> str:
        return substitute(str(text), rendered)

    said: list[Part] = []
    for number, path in found:
        document = read_structured(path)
        if not isinstance(document, dict):
            continue
        said += [Part(ROUND, f"Round {number} — {document.get('journal', '')}".rstrip()),
                 Part(OPENING, THANKS)]  # fmt: skip
        met: Counter[str] = Counter()
        for reviewer in document.get("reviewers", []):
            who = reviewer["id"]
            said.append(Part(REVIEWER, who.replace("-", " ").title()))
            for point in reviewer.get("points", []):
                said += _of_a_point(point, filled)
                if (number, who, met[who]) in refused:
                    said.append(Part(MARK, REFUSED))
                met[who] += 1
    return said


def _of_a_point(point: dict, filled: Callable[[object], str]) -> Iterator[Part]:
    yield Part(COMMENT, point["comment"].strip(), str(point["id"]))
    response = filled(str(point.get("response", "")).strip())
    yield Part(ANSWER, response) if response else Part(NONE, "")
    rebutted = filled(str(point.get("rebutted", "")).strip())
    if rebutted:
        yield Part(ANSWER, f"{NOT_MADE} {rebutted}")
    for entry in point.get("changed") or []:
        # Filled in as the reply is, since G2 holds its numbers to the results (round 1 of
        # #349: a binding went to the journal as typed).
        note = f" — {filled(entry['note'])}" if entry.get("note") else ""
        if entry["kind"] == "text":
            place = f" ({entry['section']})" if entry.get("section") else ""
            yield Part(CLAIM, f"The text now reads{place}: “{filled(entry['quote'])}”{note}")
        else:
            yield Part(CLAIM, f"Changed: {entry['kind']} `{entry['name']}`{note}")


def markdown(said: Iterable[Part]) -> str:
    """The letter in Markdown."""
    opens = {ROUND: "## ", REVIEWER: "### ", CLAIM: "- "}
    lines, before = [f"# {TITLE}", ""], ""
    for part in said:
        if before == CLAIM != part.kind:
            lines.append("")
        text = opens.get(part.kind, "") + part.text
        if part.kind == COMMENT:
            text = f"**{part.name}.** {part.text}"
        elif part.kind == NONE:
            text = "_No response recorded._"
        lines += [text] if part.kind == CLAIM else [text, ""]
        before = part.kind
    return "\n".join(lines).rstrip() + "\n"


# ----------------------------------------------------------------------- what is unfinished


def refused_in(told: Mapping[str, Any]) -> frozenset[Place]:
    """The points whose answer the check refuses, from what `respond --json` says."""
    return frozenset(
        (one["round"], by["id"], at) for one in told["rounds"] for by in one["reviewers"]
        for at, point in enumerate(by["points"]) if point["state"] == "refused"
    )  # fmt: skip


def unfinished(told: Mapping[str, Any]) -> str:
    """What keeps the letter from being sent, "" where nothing does."""
    if told["complete"]:
        return ""
    counts, why = told["counts"], []
    if counts["unanswered"]:
        why.append(f"{counts['unanswered']} of {_many(counts['points'], 'point')} "
                   f"{'is' if counts['unanswered'] == 1 else 'are'} not answered yet")  # fmt: skip
    if counts["refused"]:
        why.append(f"the check refuses {_many(counts['refused'], 'answer')}")
    return ", and ".join(why) or "the check refuses the round"


def draft(why: str) -> str:
    """The line a letter that is not ready opens with."""
    return f"Draft, not to be sent: {why}."


def _many(count: int, one: str) -> str:
    return f"{count} {one}{'' if count == 1 else 's'}"


# --------------------------------------------------------------------------------- in Word

COMMENT_STYLE, COMMENT_ID = "Reviewer Comment", "ReviewerComment"
MARK_STYLE, MARK_ID = "Not Ready", "NotReady"
#: The letter's own styles. An author who has one of the name in their `reference.docx` keeps it.
STYLES = {
    COMMENT_ID: f'<w:style w:type="paragraph" w:customStyle="1" w:styleId="{COMMENT_ID}">'
                f'<w:name w:val="{COMMENT_STYLE}"/><w:basedOn w:val="BodyText"/><w:qFormat/>'
                # A comment is not left alone at the foot of a page, its answer on the next.
                '<w:pPr><w:keepNext/><w:ind w:left="567"/></w:pPr></w:style>',
    MARK_ID: f'<w:style w:type="character" w:customStyle="1" w:styleId="{MARK_ID}">'
             f'<w:name w:val="{MARK_STYLE}"/><w:qFormat/>'
             '<w:rPr><w:b/><w:color w:val="C00000"/></w:rPr></w:style>',
}  # fmt: skip
#: How an answer is read: as the manuscript is, but that no line of one is the head of a file. "%"
#: at its start is a percentage, and a line of hyphens opens no settings.
_READ_AS = "markdown-yaml_metadata_block-pandoc_title_block"


@dataclass(frozen=True)
class Made:
    """The Word file, what is found of it, which where it fails keeps it from being sent, the
    works its answers cite that the library has no entry for, whose citations are printed as they
    were typed, and why it is a draft, as its first line says, "" where it is none."""

    path: Path
    report: Report
    unknown: tuple[str, ...]
    why: str

    @property
    def not_held(self) -> str:
        """The sentence for the works the library lacks, "" where it has them all."""
        if not self.unknown:
            return ""
        return (f"literature/references.bib has no entry for {', '.join(self.unknown)}, so each is "
                "printed as it was typed")  # fmt: skip


def word(project: Project, told: Mapping[str, Any]) -> Made:
    """Write the letter in the build folder. `told` is what `respond --json` says of the rounds.
    `BuildError` where pandoc is not here or refuses, where an answer places a picture that would
    be fetched, and where Word holds the file open."""
    from manuscript_guard.build import document
    from manuscript_guard.build.blinding import Quoted, check_blinded
    from manuscript_guard.build.hidden_text import check_hidden_text
    from manuscript_guard.gates.citations import bib_keys

    program = document.pandoc()
    output, root = project.path("build") / DOCUMENT, project.root.resolve()
    document.refuse_held_open(output)
    said = parts(project, refused_in(told)) or []
    answers = _Answers(bib_keys(project))
    read = _read(said, program, root)
    # A remark of the authors' to themselves is text in the round's file, and no reply in a letter.
    ours = {at: len(NOT_MADE.split()) * bool(re.match(rf"{NOT_MADE}(?!\w)", said[at].text))
            for at in read}  # fmt: skip
    blank = {at for at, blocks in read.items() if _says(answers.kept(blocks)) <= ours[at]}
    said = [Part(NONE, "") if at in blank else part for at, part in enumerate(said)]
    prints = f"{_many(len(blank), 'answer')} {'prints' if len(blank) == 1 else 'print'} nothing"
    why = ", and ".join(one for one in (unfinished(told), prints if blank else "") if one)
    blocks = _blocks([Part(MARK, draft(why))] if why else [], {}, answers)
    blocks += _blocks(said, read, answers)
    warned = in_word(project, program, output, blocks, answers, title=TITLE)
    theirs = Quoted(COMMENT_ID, [one for part in said if part.kind == COMMENT
                                 for one in _typed(part)])  # fmt: skip
    found = (warned.merge(check_blinded(project, output, quoted=theirs))
             .merge(check_hidden_text(output)))  # fmt: skip
    return Made(output, found, tuple(sorted(answers.unknown)), why)


def in_word(project: Project, program: str, output: Path, blocks: list[dict], answers: _Answers,
            *, title: str = "") -> Report:  # fmt: skip
    """Write a letter's `blocks` as the Word file `output`, the works it cites at its end, and give
    what pandoc warned of."""
    from manuscript_guard.build import document, kept, offline, pandoc_run

    build, root = project.path("build"), project.root.resolve()
    if answers.cited:
        blocks = [*blocks, _heading(1, WORKS), {"t": "Div", "c": [["refs", [], []], []]}]
    letter = {
        "pandoc-api-version": _asked(program, "")["pandoc-api-version"],
        "meta": {**({"title": {"t": "MetaInlines", "c": _plain(title)}} if title else {}),
                 "lang": {"t": "MetaString", "c": document.document_language(project)}},
        "blocks": blocks,
    }  # fmt: skip
    (build / ".cache").mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="letter-", dir=build / ".cache",
                                     ignore_cleanup_errors=True) as folder:  # fmt: skip
        source = Path(folder) / "letter.json"
        source.write_text(json.dumps(letter), encoding="utf-8")
        command = [program, "--standalone", "-f", "json", str(source.resolve()), "-o",
                   str(output.resolve()),
                   f"--reference-doc={_reference(program, Path(folder)).resolve()}"]  # fmt: skip
        if answers.cited:
            library = document.relative_to_root(project, project.path("literature")
                                                / "references.bib")  # fmt: skip
            command += ["--citeproc", f"--bibliography={library}"]
        kept.make_way(project, output)
        done = pandoc_run.run(command, cwd=root, env=offline.environment())
    if refusal := offline.stopped(done.stderr):
        kept.take_away(project, output)
        raise refusal
    if done.returncode != 0:
        raise document._pandoc_failed(done.stderr, output)
    kept.written(project, output)
    return document.pandoc_warned(done.stderr, output)


def _reference(program: str, folder: Path) -> Path:
    """The author's reference document or pandoc's own, with the letter's styles."""
    from manuscript_guard.build import styles

    held = ""
    if theirs := styles.user_reference(program):
        try:
            with zipfile.ZipFile(theirs) as archive:
                held = archive.read("word/styles.xml").decode("utf-8", errors="replace")
        except (OSError, KeyError, zipfile.BadZipFile):
            pass  # `reference_with` reads it next, and says what is wrong with it
    ours = "".join(style for name, style in STYLES.items() if f'w:styleId="{name}"' not in held)
    return styles.reference_with(program, folder / "reference.docx", ours)


def _asked(
    program: str, text: str, what: str = "the answers to the reviewers"
) -> dict[str, Any]:
    """pandoc's reading of `text`, some Markdown. `BuildError` where it cannot read it."""
    from manuscript_guard.build import offline, pandoc_run
    from manuscript_guard.build.document import BuildError

    done = pandoc_run.run([program, "-f", _READ_AS, "-t", "json"], input=text.encode("utf-8"),
                          env=offline.environment())  # fmt: skip
    if done.returncode != 0:
        raise BuildError(f"pandoc could not read {what}:\n{done.stderr}")
    return json.loads(done.stdout)


#: What a definition of a note or of a link has after its name.
_DEFINES = "]:"


def _read(said: list[Part], program: str, root: Path) -> dict[int, list[dict]]:
    """The authors' parts as pandoc reads them, by their place in the letter: all in one run, each
    after a mark. One that defines a note or a link is read alone, since two may give theirs one
    name; and all are, where a part left something open that took in the next one's mark."""
    from manuscript_guard.build.elsewhere import refuse_elsewhere

    texts = {at: part.text for at, part in enumerate(said) if part.kind in (ANSWER, CLAIM)}
    for text in texts.values():
        refuse_elsewhere(text, root, program, offline=True)
    mark = "mgpart"
    while any(mark in text for text in texts.values()):
        mark += "x"
    apart = {at for at, text in texts.items() if _DEFINES in text}
    joined = "".join(f"{mark}{at}\n\n{text}\n\n" for at, text in texts.items() if at not in apart)
    read: dict[int, list[dict]] = {}
    for block in _asked(program, joined)["blocks"]:
        one = block["c"][0] if block["t"] == "Para" and len(block["c"]) == 1 else {}
        if one.get("t") == "Str" and one["c"].startswith(mark):
            read[int(one["c"].removeprefix(mark))] = []
        elif read:
            read[next(reversed(read))].append(block)
    if not _each_whole(read, set(texts) - apart, mark):
        read, apart = {}, set(texts)
    return read | {at: _asked(program, texts[at])["blocks"] for at in apart}


def _each_whole(read: dict[int, list[dict]], asked: set[int], mark: str) -> bool:
    """Whether every part asked for was read, and none took in another's mark."""
    return set(read) == asked and mark not in json.dumps(list(read.values()))


def _blocks(said: list[Part], read: dict[int, list[dict]], answers: _Answers) -> list[dict]:
    blocks: list[dict] = []
    before = ""
    for at, part in enumerate(said):
        if part.kind == CLAIM:
            # On its line, with no space above it as a paragraph has.
            item = [{**one, "t": "Plain"} if one["t"] == "Para" else one
                    for one in answers.kept(read[at])]  # fmt: skip
            if before == CLAIM:
                blocks[-1]["c"].append(item)
            else:
                blocks.append({"t": "BulletList", "c": [item]})
        elif part.kind in (ROUND, REVIEWER):
            blocks.append(_heading(1 if part.kind == ROUND else 2, part.text))
        elif part.kind == COMMENT:
            blocks.append(_comment(part))
        elif part.kind == ANSWER:
            blocks += answers.kept(read[at])
        elif part.kind == OPENING:
            blocks.append({"t": "Para", "c": _plain(part.text)})
        else:
            words = _plain(part.text or UNANSWERED)
            blocks.append({"t": "Para", "c": [{"t": "Span", "c": [_styled(MARK_STYLE), words]}]})
        before = part.kind
    return blocks


def _styled(name: str) -> list:
    return ["", [], [["custom-style", name]]]


def _heading(level: int, text: str) -> dict:
    return {"t": "Header", "c": [level, ["", [], []], _plain(text)]}


def _plain(text: str) -> list[dict]:
    """Words as they are, a space between two; one that is not to be broken at stays in them."""
    found: list[dict] = []
    for one in re.findall(r"[^ \t\r\n\f\v]+", text):
        found += [{"t": "Str", "c": one}, {"t": "Space"}]
    return found[:-1]


#: A line of a comment that its reviewer began for an item of a list.
_ITEM = re.compile(r"\s*(?:[-*+•–—]|\(?(?:[0-9]{1,3}|[A-Za-z]|[ivx]{1,4})[.)])\s")


def set_as_typed(comment: str) -> list[list[dict]]:
    """A comment's paragraphs, their words read as nothing but words. A line that was wrapped goes
    on, and an item of a list keeps its own."""
    paragraphs = []
    for text in re.split(r"\n[ \t\r]*\n", _seen(comment)):
        words: list[dict] = []
        for line in filter(str.strip, text.split("\n")):
            if words:
                words.append({"t": "LineBreak"} if _ITEM.match(line) else {"t": "Space"})
            words += _plain(line)
        if words:
            paragraphs.append(words)
    return paragraphs or [[]]


def _seen(comment: str) -> str:
    """A comment without the characters nobody sees that text pasted from a browser may have in its
    words. A document that is sent holds none, and these are not the authors' to take out."""
    from manuscript_guard.hidden.words import ZERO_WIDTH, zero_width_in

    pieces, at = [], 0
    for spot in zero_width_in(comment):
        pieces.append(comment[at:spot.start])
        pieces += [one for one in comment[spot.start:spot.end]
                   if one not in ZERO_WIDTH and not 0xE0000 <= ord(one) < 0xE0080]  # fmt: skip
        at = spot.end
    return "".join(pieces) + comment[at:]


def _typed(part: Part) -> list[str]:
    """The words of each paragraph a comment is set in, its point's name before the first."""
    first, *more = ["".join(one.get("c", " ") for one in words)
                    for words in set_as_typed(part.text)]  # fmt: skip
    return [f"{part.name}. {first}", *more]


def _comment(part: Part) -> dict:
    first, *more = [[{"t": "Emph", "c": words}] if words else []
                    for words in set_as_typed(part.text)]  # fmt: skip
    name = {"t": "Strong", "c": _plain(f"{part.name}.")}
    paragraphs = [[name, {"t": "Space"}, *first], *more]
    return {"t": "Div", "c": [_styled(COMMENT_STYLE), [{"t": "Para", "c": one}
                                                       for one in paragraphs]]}  # fmt: skip


#: One tag of a text and nothing after it, each of its attributes with a value: words between two
#: signs are none, "<LOD and >ULOQ" and the pairs "where a<b and c>d".
_TAG = re.compile(
    r"</?(?:a|abbr|b|big|br|caption|center|cite|code|dd|del|details|div|dl|dt|em|figcaption|figure"
    r"|font|h[1-6]|hr|i|img|ins|kbd|li|mark|ol|p|pre|q|s|samp|section|small|span|strike|strong|sub"
    r"|summary|sup|table|tbody|td|tfoot|th|thead|tr|tt|u|ul|var|wbr)"
    r"(?:\s+(?:open|reversed|[\w:-]+\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s\"'=<>`]+)))*\s*/?>",
    re.IGNORECASE,
)
#: Remarks that a text holds and does not print.
_REMARKS = re.compile(r"(?:<!--(?:(?!-->).)*-->\s*)+", re.DOTALL)
_BREAK = re.compile(r"<br\b[^<>]*>", re.IGNORECASE)


@dataclass
class _Answers:
    """What the authors wrote, as a letter in Word can hold it, and the works it cites. `under` is
    how many levels of heading stand over it."""

    held: frozenset[str]
    under: int = 2
    cited: set[str] = field(default_factory=set)
    unknown: set[str] = field(default_factory=set)

    def kept(self, node: Any) -> Any:
        if isinstance(node, list):
            return [kept for one in node for kept in self._each(one)]
        if isinstance(node, dict):
            return {name: self.kept(value) for name, value in node.items()}
        return node

    def _each(self, one: Any) -> list:
        kind = one.get("t") if isinstance(one, dict) else None
        if kind in ("RawInline", "RawBlock"):
            form, text = one["c"]
            if form == "openxml":  # Word's own, such as a page break
                return [one]
            words = self._raw(form, text)
            return words if kind == "RawInline" else [{"t": "Para", "c": words}] if words else []
        if kind == "Header":  # under the reviewer's name, whatever its own level
            level, attributes, words = one["c"]
            return [{"t": kind, "c": [min(level + self.under, 9), attributes, self.kept(words)]}]
        if kind == "Cite":
            keys = {citation["citationId"] for citation in one["c"][0]}
            if missing := keys - self.held:
                self.unknown |= missing
                return one["c"][1]
            self.cited |= keys
        return [self.kept(one)]

    def _raw(self, form: str, text: str) -> list[dict]:
        """What pandoc would leave out of a Word file, printed as it was typed. A tag and a remark
        are left out."""
        if form == "html":
            if _BREAK.fullmatch(text.strip()) and _TAG.fullmatch(text.strip()):
                return [{"t": "LineBreak"}]
            if _TAG.fullmatch(text.strip()) or _REMARKS.fullmatch(text.strip()):
                return []
        # pandoc takes the space after a LaTeX command for the command's.
        return _plain(text) + ([{"t": "Space"}] if text[-1:].isspace() else [])


#: What holds its text as its last part, and has nothing under it.
_HOLDS_TEXT = ("Code", "CodeBlock", "Math", "RawInline", "RawBlock")


def _says(node: Any) -> int:
    """How many words, formulas, pieces of code and pictures what is kept of an answer prints."""
    if isinstance(node, list):
        return sum(_says(one) for one in node)
    if not isinstance(node, dict):
        return False
    kind = node.get("t")
    if kind == "Str":
        return bool(node["c"].strip())
    if kind in _HOLDS_TEXT:
        text = node["c"][-1]
        return bool((re.sub(r"<[^>]*>", "", text) if kind.startswith("Raw") else text).strip())
    return (kind == "Image") + sum(_says(one) for one in node.values())
