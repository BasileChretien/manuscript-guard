"""G6 — does this read as though a person wrote it?

The rules come from the English Wikipedia essay "Signs of AI writing", adapted for journal
prose. What the gate can honestly claim is narrow and worth stating: it detects *habits*,
not authorship. A person who writes "it is important to note" is flagged and a model that
avoids every listed construction is not. It is a style check with a specific and
well-catalogued target, not a detector.

Three severities, and the split is what makes it usable:

* **fail** — model output artefacts. `oaicite`, `[cite: 1]`, "as of my last training data".
  These have no innocent reading and should never survive to a submission.
* **warn** — constructions with a defensible use but a strong association. Reported once
  each, with the reason, so an author can disagree and move on.
* **warn on rate** — ordinary scientific words that are a tell only in quantity. "Robust"
  describes a standard error; six "crucial"s in four hundred words does not describe
  anything. Counting occurrences here rather than flagging them is the difference between a
  gate that gets used and one that gets switched off.

Vague attribution gets the one check an encyclopedia cannot use: "studies have shown" is
reported only when no citation appears nearby, because in a manuscript the fix is a
reference rather than a rewrite.

A placeholder reaches the document from more than the manuscript: a "TBD" drawn in a figure,
a "TODO" in a table's caption written by the analysis, or in the note of a cited reference.
So the rules marked `elsewhere` also read the text of each figure G3 reads, the caption of
each table in the results, and the fields of each cited entry of `references.bib` that a
reference list can print.

Words written to the reviewers or to a model, "As requested by Reviewer 2, we added", are
the residue of a revision (`revision-residue`), read in the manuscript only: the response
to the reviewers is where they belong, and G6 never reads it. Each is reported wherever it
stands. Those that answer one reviewer or point at this manuscript warn until submission and
fail there; those a paper about peer review also writes warn at every stage.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from manuscript_guard.contracts._schema import read_text
from manuscript_guard.contracts.project import Project
from manuscript_guard.contracts.results import Results
from manuscript_guard.findings import FAIL, WARN, Finding, Report, cut, on_one_line
from manuscript_guard.gates.figures import TEXT_FORMATS, _extract_text
from manuscript_guard.gates.numbers import source_files
from manuscript_guard.gates.recycling import (
    _CITED_BEFORE,
    _CITED_YEAR,
    _LETTERS,
    _ONE_CITED,
    _is_author_year,
)
from manuscript_guard.hidden.words import zero_width_in
from manuscript_guard.keys import in_supplement, placed
from manuscript_guard.literature.bibfile import read_entries
from manuscript_guard.said import Said, say
from manuscript_guard.shipped import shipped_yaml
from manuscript_guard.text.masking import mask
from manuscript_guard.text.sections import count_words
from manuscript_guard.zotero.citations import NARRATIVE, bracketed

GATE = "G6"
DATA = Path(__file__).parent.parent / "data" / "ai_writing.yaml"

# How far either side of a claim a supporting citation may sit.
CITATION_WINDOW = 240
BIB_FILE = "references.bib"
#: Fields of a reference that no reference list prints, or that are the type of the entry: its
#: kind, and a field named `type`, which the reader keeps under `type_field` and which was
#: never read here (round 2 of #345).
UNPRINTED = frozenset(
    {"abstract", "annotation", "annote", "comment", "file", "keywords", "langid", "language",
     "mendeley-tags", "type", "type_field", "urldate"}
)  # fmt: skip


@dataclass(frozen=True)
class Rules:
    artefacts: tuple[dict, ...]
    phrases: tuple[dict, ...]
    vague: tuple[dict, ...]
    density: tuple[dict, ...]
    structure: tuple[dict, ...]
    source: str
    residue: tuple[dict, ...] = ()


#: A name in a residue pattern, `{{one}}`, for the words of `residue_words` it stands for.
_NAMED = re.compile(r"\{\{(\w+)\}\}")


@lru_cache(maxsize=1)
def load_rules() -> Rules:
    document = shipped_yaml(DATA)
    words = document.get("residue_words", {})
    # A name may stand in the words of another, one level down: `one` holds `numbered`.
    words = {name: _NAMED.sub(lambda m: f"(?:{words[m.group(1)]})", text)
             for name, text in words.items()}  # fmt: skip
    return Rules(
        artefacts=tuple(document.get("artefacts", ())),
        phrases=tuple(document.get("phrases", ())),
        vague=tuple(document.get("vague_attribution", ())),
        density=tuple(document.get("density", ())),
        structure=tuple(document.get("structure", ())),
        source=document.get("source", ""),
        residue=tuple(
            {**rule, "pattern": _NAMED.sub(lambda m: f"(?:{words[m.group(1)]})", rule["pattern"])}
            for rule in document.get("residue", ())
        ),
    )


def check_writing(
    project: Project, results: Results | None = None, *, submission: bool = False,
    zero_width: bool = True, printed: Mapping[str, str] | None = None,
) -> Report:
    """`submission` makes a failure of each residue that answers one reviewer or points at
    this manuscript, which warns before it. `zero_width` is off for a paper given to
    `audit`, which has no stages and counts such words of a Word file itself. `printed` is
    each value's printed form by its name: the words a rate is held to count a bound value
    for the words it prints, as G4's count does, and for one where it is not given."""
    from manuscript_guard.text.reader import LATEX, manuscript_format

    rules = load_rules()
    folder = project.path("manuscript")
    typed_lists: list[Elsewhere] = []
    if manuscript_format(folder) == LATEX:
        read, words, cited, listed = _latex_texts(folder)
        report, totals = _judged(read, words, rules, submission=submission, cited=cited,
                                 listed=listed)  # fmt: skip
        typed_lists = _typed_lists(folder)
        typed = [(path, text) for path, text, _prose in read]
    else:
        corpus = [(path, read_text(path)) for path in source_files(folder)]
        report, totals = judge_texts(corpus, rules, submission=submission, printed=printed)
        typed = corpus
    printed = _elsewhere(project, results)
    elsewhere = printed + typed_lists
    for where in elsewhere:
        report = report.merge(_artefacts_elsewhere(rules, where, totals))
    if zero_width:
        report = report.merge(_zero_width(typed, printed + typed_lists, submission))

    return report.with_counts(
        prose_words=totals["words"],
        writing_artefacts=totals["artefacts"],
        writing_phrases=totals["phrases"],
        writing_vague=totals["vague"],
        writing_residue=totals["residue"],
        writing_texts_elsewhere=len(elsewhere),
    )


def _zero_width(
    typed: list[tuple[Path, str]], printed: list[Elsewhere], submission: bool
) -> Report:
    """Each word of the manuscript's files, and of a text that reaches the document from
    outside them (`_elsewhere`: a cited reference's printed fields, a table's caption, a
    figure's text, a reference list typed in `thebibliography`), with a zero-width
    character inside it, as `hidden.words` reads one. The Word build refuses the document
    such a word is printed in, at every stage, and said so only once the document was
    written (F11 of the Known-gaps triage; Basile, 2026-12-10): here it is a warning while
    the paper is written, and a failure at submission. The hint promises nothing of the
    build: from LaTeX, pdflatex stops on the character and xelatex and lualatex print the
    word with it, and no build reads a figure's text (round 1 of #1009)."""
    hint = ("it prints nothing and no reader sees it: type the word again" if submission else
            "it prints nothing and no reader sees it: type the word again; it fails at submission")
    severity = FAIL if submission else WARN
    findings = []
    for path, text in typed:
        for spot in zero_width_in(text):
            findings.append(Finding(
                gate=GATE, code="zero-width-in-word", severity=severity,
                message=spot.why, path=path, line=text.count("\n", 0, spot.start) + 1,
                hint=hint, subject=f"zero-width: {spot.said.casefold()}", at=spot.start,
                span=(spot.start, spot.end),
                sentence=placed(text, spot.start, in_supplement(path)),
            ))  # fmt: skip
    for where in printed:
        for spot in zero_width_in(where.text):
            findings.append(Finding(
                gate=GATE, code="zero-width-in-word", severity=severity,
                message=say("{why}, in {where}", why=spot.why, where=where.named()),
                path=where.path, line=where.line,
                hint=hint, subject=f"zero-width: {spot.said.casefold()}", at=spot.start,
                sentence=placed(where.text, spot.start, in_supplement(None)),
            ))  # fmt: skip
    return Report(tuple(findings))


def _prose(corpus: list[tuple[Path, str]]) -> list[tuple[Path, str, str]]:
    """Each text with its prose: citations, code and bindings are not the author's cadence."""
    return [(path, text, mask(text).replace("\x00", " ")) for path, text in corpus]


def judge_texts(
    corpus: list[tuple[Path, str]], rules: Rules | None = None, *, submission: bool = False,
    printed: Mapping[str, str] | None = None,
) -> tuple[Report, dict[str, int]]:
    """What G6 says of manuscript texts on their own, and its totals: the artefacts, phrases,
    residue, vague attributions and rates of `check_writing`, without the figures, captions
    and cited fields it also reads. `tools/g6_baseline.py` judges papers written by people
    with it."""
    read = _prose(corpus)
    words = sum(count_words(text, printed) for _path, text, _prose in read)
    return _judged(read, words, rules or load_rules(), submission=submission)


def _judged(
    read: list[tuple[Path, str, str]],
    words: int,
    rules: Rules,
    *,
    submission: bool = False,
    cited: dict[Path, list[int]] | None = None,
    listed: dict[Path, list[tuple[int, int]]] | None = None,
) -> tuple[Report, dict[str, int]]:
    """What G6 says of texts read: each as typed and its prose, with the words a journal
    counts in them, and, for a LaTeX file, where its citation commands stand and, in a
    document that sets out an algorithm or a listing, where the file's algorithms run
    (`_listed_in`)."""
    report = Report()
    totals = {"words": words, "artefacts": 0, "phrases": 0, "vague": 0, "residue": 0}
    for path, text, prose in read:
        report = report.merge(_artefacts(rules, path, text, totals))
        report = report.merge(_phrases(rules, path, text, prose, totals))
        algorithms = None if listed is None else listed.get(path)
        report = report.merge(_residue(rules, path, text, prose, totals, submission, algorithms))
        report = report.merge(_vague(rules, path, text, prose, totals,
                                     None if cited is None else cited.get(path, [])))  # fmt: skip
    return report.merge(_density(rules, read, totals["words"])), totals


def _latex_texts(
    folder: Path,
) -> tuple[list[tuple[Path, str, str]], int, dict[Path, list[int]], dict[Path, list]]:
    """A LaTeX manuscript as G6 reads it (DESIGN.md, "LaTeX manuscripts", step 7): each file
    of its documents as typed, where the artefacts are looked for as in a Markdown file; its
    prose as the reader masks it, where the phrases and the residue are; where each of its
    citation commands stands, which a vague attribution is judged against; the words a
    journal would count, as G4 counts them in the document's printed view; and the algorithms
    and listings the residue reads apart (`_listed_in`). The author's packages are no text of
    the paper."""
    from manuscript_guard.text.latex.structure import read_document

    documents = [read_document(folder, supplementary=supplementary).sources
                 for supplementary in (False, True)]  # fmt: skip
    return (*_read_latex(folder, documents), _listed_in(folder, documents))


#: Where an environment that sets out an algorithm begins or ends: algorithmic's
#: (algorithmicx, algpseudocode), the `algorithm` float around it, and algorithm2e's, whose
#: `algorithm` holds the lines itself.
_ALGORITHM = re.compile(r"\\(begin|end)\s*\{(?:algorithmic|algorithm2e\*?|algorithm\*?)\}")


def _listed_in(folder: Path, documents: list) -> dict[Path, list[tuple[int, int]]]:
    """Each file of a document that sets out an algorithm or a listing, with where the file's
    algorithms run: a paper that numbers the lines of one points at them so, "the stride is
    set (line 8)", and an algorithm's lines are no prose for the residue to read (corpus
    round, 2026-10-23). A file of a document that sets out neither is not listed. An
    environment is read where the reader reads it: not in a comment, a listing, code, what
    TeX does not print, or a definition's body (`_read_at`)."""
    from manuscript_guard.text.latex.printed import _spans

    listed: dict[Path, list[tuple[int, int]]] = {}
    for document in documents:
        found: dict[Path, list[tuple[int, int]]] = {}
        listing = False
        for source in document:
            if source.path.lower().endswith(".sty"):
                continue  # the author's packages are no text of the paper (`_read_latex`)
            spans = _spans(source.text, _ALGORITHM, 0, len(source.text), _read_at(source.reading))
            found[folder / source.path] = spans
            listing = listing or bool(source.reading.listings) or bool(spans)
        if listing:
            listed.update(found)
    return listed


def _read_at(reading):
    """Whether the reader reads an offset of a LaTeX file: not in a comment, a listing, code,
    what TeX does not print, or a definition's body."""
    from manuscript_guard.text.latex.printed import _passed_over

    passed, _comments = _passed_over(reading)

    def read(at: int) -> bool:
        return passed(at) and not any(start <= at < end for start, end in reading.bodies)

    return read


def _read_latex(
    folder: Path, documents: list
) -> tuple[list[tuple[Path, str, str]], int, dict[Path, list[int]]]:
    """`_latex_texts` of documents read, each the include tree's sources."""
    from manuscript_guard.text.latex.printed import printed_view

    read: list[tuple[Path, str, str]] = []
    cited: dict[Path, list[int]] = {}
    words = 0
    for document in documents:
        sources = [source for source in document if not source.path.lower().endswith(".sty")]
        for source in sources:
            path = folder / source.path
            read.append((path, _latex_typed(source), _latex_prose(source)))
            cited[path] = _cited_at(source)
        words += count_words(printed_view([source for source in sources if not source.loose]))
        words += sum(count_words(printed_view([source])) for source in sources if source.loose)
    return read, words, cited


def _latex_typed(source) -> str:
    """A LaTeX file as typed, where an artefact or a placeholder is looked for, in a comment
    too, as in a Markdown file's comment: its body, to `\\end{document}`, past which LaTeX
    prints nothing. Its preamble is as the reader reads it, the title and an abstract, without
    a definition's body, which prints where it is used: a package's name is no text,
    `\\usepackage{fixme}` none, and nor is `\\newcommand{\\todo}` (rounds 1 and 2 of step 7b). A
    reference list typed in `thebibliography` is read as `references.bib`'s fields are
    (`_typed_lists`)."""
    from manuscript_guard.text.latex.mask import NUL

    reading = source.reading
    body = reading.body_start if reading.body_start >= 0 else len(source.text)
    end = reading.body_end if reading.body_end >= 0 else len(source.text)
    preamble = _blank(reading.masked[:body].replace(NUL, " "), reading.bodies)
    typed = preamble + source.text[body:end] + _blank(source.text[end:], [(0, len(source.text))])
    # Past a refusal nothing is read, a comment no more than the rest (Basile, 2026-11-11:
    # read as typed, a template's commented-out text was G6's findings).
    unread = [(refusal.offset, len(typed)) for refusal in reading.refusals]
    # Nor is anything in a block skipped, a `\makeatletter`'s or a conditional's (2026-11-13).
    unread += [(block.offset, block.end) for block in reading.skipped]
    return _blank(typed, [*reading.references, *unread])


#: Where an entry of a typed reference list opens.
_BIBITEM = re.compile(r"\\bibitem(?![A-Za-z])")


def _typed_lists(folder: Path) -> list[Elsewhere]:
    """Each reference list a LaTeX file types in `thebibliography`, as a cited entry's fields
    in `references.bib` are read: only a placeholder there no title holds, `TODO` in capitals
    and not "Todo lo que" (round 2 of step 7b)."""
    from manuscript_guard.text.latex.structure import read_document

    return _typed_lists_of(folder, [read_document(folder, supplementary=supplementary).sources
                                    for supplementary in (False, True)])  # fmt: skip


def _typed_lists_of(folder: Path, documents: list) -> list[Elsewhere]:
    """`_typed_lists` of documents read, each the include tree's sources: each entry apart,
    from its `\\bibitem`, so that a finding names the entry's line (round 3 of step 7b)."""
    found = []
    for document in documents:
        for source in document:
            for start, end in source.reading.references:
                cuts = [start, *(item.start() for item in _BIBITEM.finditer(source.text, start, end)
                                 if item.start() > start), end]  # fmt: skip
                for at, stop in zip(cuts, cuts[1:], strict=False):
                    found.append(Elsewhere(folder / source.path, source.text[at:stop],
                                           lambda: say("the reference list typed in "
                                                       "thebibliography"),
                                           source.text.count("\n", 0, at) + 1))  # fmt: skip
    return found


def _latex_prose(source) -> str:
    """A LaTeX file's prose, the phrases', the residue's and the rates': what the reader
    keeps, at the same offsets, a space where it blanks; but a typed table's cells and a
    reference list, as a Markdown table's rows count no words and its references are none of
    the source (round 1 of step 7b)."""
    from manuscript_guard.text.latex.mask import NUL

    reading = source.reading
    return _blank(reading.masked.replace(NUL, " "), (*reading.tables, *reading.references))


def _blank(text: str, spans) -> str:
    """`text` with each span a space, its line breaks kept."""
    chars = list(text)
    for start, end in spans:
        for index in range(start, min(end, len(chars))):
            if chars[index] != "\n":
                chars[index] = " "
    return "".join(chars)


def _cited_at(source) -> list[int]:
    """Where each citation command of a LaTeX file stands, as `[@...]` stands in Markdown;
    not `\\nocite`, which prints nothing beside a claim (round 1 of step 7b)."""
    return [found.start for found in source.reading.cited
            if not source.text.startswith("\\nocite", found.start)]  # fmt: skip


def rates(corpus: list[tuple[Path, str]], rules: Rules | None = None) -> dict[str, float]:
    """Each rate rule's occurrences per 1000 words over the texts together, whatever its
    threshold: the number `_density` holds to `per_1000`. Empty under 200 words, where G6
    holds no rate."""
    rules = rules or load_rules()
    read = _prose(corpus)
    words = sum(count_words(text) for _path, text, _prose in read)
    if words < 200:
        return {}
    joined = "\n".join(prose for _path, _text, prose in read)
    return {rule["id"]: 1000 * len(_hits(rule, joined)) / words
            for rule in (*rules.density, *rules.structure)}  # fmt: skip


def _line_of(text: str, match: re.Match[str]) -> int:
    """The line of the file the matched words begin on.

    `text` is the file as read, never the prose the rules match in: masking keeps every
    offset and blanks the line ends inside a comment (and did inside a listing and the front
    matter until the corpus round of 2026-10-23), so a count in the prose fell short by each
    of those lines, and a phrase under a comment was reported on the comment. And the
    words, not the match: a rule that opens with `^\\s*`
    matches from the first blank line above a paragraph, and its finding was put there.
    """
    found = match.group(0)
    offset = match.start() + len(found) - len(found.lstrip())
    return text.count("\n", 0, offset) + 1


def _keyed(rule: dict, match: re.Match[str], text: str, path: Path | None) -> dict:
    """What a G6 finding's key is made of (`keys`): the rule's id and the words it matched,
    in lower case with one space between them, and the sentence the words begin in, `text`
    being the file as read (or a text outside the manuscript, with no `path`); and where the
    words stand in that file."""
    found = match.group(0)
    at = match.start() + len(found) - len(found.lstrip())
    words = " ".join(found.split()).casefold()
    return {"subject": f"{rule['id']}: {words}", "at": at,
            "span": None if path is None else (at, match.start() + len(found.rstrip())),
            "sentence": placed(text, at, in_supplement(path))}


def _context(text: str, start: int, end: int) -> str:
    left = max(0, start - 40)
    return on_one_line(cut(text, end + 40, left))


def artefacts_in(
    rules: Rules, text: str, *, manuscript: bool
) -> Iterator[tuple[dict, re.Match[str]]]:
    """Each artefact in `text`, with the rule that found it. In the manuscript every rule,
    and a word marked `any_case_in_manuscript` in any case; elsewhere only the rules marked
    `elsewhere`, as they are written. What two rules find in one place is one artefact,
    "[CITATION NEEDED]" a slot and capitals both, and is said once."""
    taken: list[tuple[int, int]] = []
    for rule in rules.artefacts:
        if not manuscript and not rule.get("elsewhere"):
            continue
        any_case = manuscript and rule.get("any_case_in_manuscript")
        flags = re.MULTILINE | (re.IGNORECASE if any_case else 0)
        for match in re.finditer(rule["pattern"], text, flags):
            if any(start < match.end() and match.start() < end for start, end in taken):
                continue
            words = match.start() + len(match.group(0)) - len(match.group(0).lstrip())
            if rule.get("paragraph_start") and _continues_a_sentence(text, words):
                continue
            taken.append(match.span())
            yield rule, match


#: The end of a line of prose whose sentence runs on into the next line: a word or a number,
#: a comma, a semicolon, a colon or a dash, and any closing marks after it ("reported",
#: "Table 2,", "[@key]", "small –"); a closing brace, a dollar sign or `\%`, where a command,
#: a formula or a percentage of a LaTeX paragraph ends its line, and "et al.", whose stop
#: most often ends no sentence (Basile, 2026-12-10). And a word broken by a hyphen at the
#: line's end, as a PDF's text keeps it, whose second half opens the next line: "expo-/sure"
#: (window C of the real-paper corpus). The hyphen is the ASCII one, U+2010, U+2011 or the
#: soft hyphen U+00AD, the class `assistant-voice` refuses as an opener's end (round 2 of
#: #779).
_RUNS_ON = re.compile(
    r"(?:[\w,;:–—}$]|\\%|\bet al\.|(?<!-)--|(?<=\w)[-\u2010\u2011\u00ad])[)\]*_'\"’”]*[ \t\r]*$"
)
#: A line that is no prose whatever it ends with: a heading, a LaTeX or an HTML comment.
_NOT_PROSE = re.compile(r"[ \t]{0,3}#{1,6}(?:[ \t]|$)|[ \t]*%|[ \t]*<!--")


def _continues_a_sentence(text: str, at: int) -> bool:
    """Whether the words at `at` carry on a sentence from the line before: they begin their
    line in lower case, and the line before is prose that does not end its sentence. In a
    hard-wrapped paragraph a line can start in the middle of a sentence, "The analysis
    reported / here is the third protocol". A chat assistant's reply opens with a capital,
    "Certainly!", "Here is the", so a capital is read as an opening whatever stands before
    it, a bold label, `\\maketitle`, a sentence's end before a citation mark (round 3 of
    #538); so is a word in lower case after anything but running prose (round 2)."""
    start = text.rfind("\n", 0, at) + 1
    if start == 0 or text[start:at].strip() or not text[at : at + 1].islower():
        return False
    before = text[text.rfind("\n", 0, start - 1) + 1 : start - 1]
    return _NOT_PROSE.match(before) is None and _RUNS_ON.search(before) is not None


def _artefacts(rules: Rules, path: Path, text: str, totals: dict) -> Report:
    report = Report()
    for rule, match in artefacts_in(rules, text, manuscript=True):
        totals["artefacts"] += 1
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="model-artefact",
                # The words, not the blank lines a paragraph's rule reads through to them.
                message=say("{found} — {why}", found=repr(cut(match.group(0).strip(), 60)),
                            why=rule["why"]),
                path=path,
                line=_line_of(text, match),
                context=_context(text, match.start(), match.end()),
                hint="remove it; this cannot appear in a submitted manuscript",
                **_keyed(rule, match, text, path),
            )
        )
    return report


@dataclass(frozen=True)
class Elsewhere:
    """A text outside the manuscript that reaches the document: where it is, and what names
    it in a finding, made only where there is one, since a paper has thousands of these."""

    path: Path
    text: str
    named: Callable[[], Said]
    line: int | None = None


def _elsewhere(project: Project, results: Results | None) -> list[Elsewhere]:
    """The text of every figure, the caption of every table, and the printed fields of every
    cited reference, each as one text."""
    found: list[Elsewhere] = []
    figures = project.path("figures")
    if figures.is_dir():
        for path in sorted(figures.rglob("*")):
            if path.is_file() and path.suffix.lower() in TEXT_FORMATS:
                text = _extract_text(path)
                if text:
                    found.append(Elsewhere(path, text, lambda path=path: say(
                        "the text of {file}", file=path.name)))  # fmt: skip
    for key, table in sorted((results.tables if results else {}).items()):
        if table.caption:
            found.append(Elsewhere(table.source, table.caption, lambda key=key: say(
                "the caption of table {key}", key=repr(key))))  # fmt: skip
    return found + _cited_fields(project)


def _cited_fields(project: Project) -> list[Elsewhere]:
    path = project.path("literature") / BIB_FILE
    if not path.is_file():
        return []
    from manuscript_guard.text.reader import citation_uses

    # The keys the manuscript cites, in its format: a LaTeX file's `\\nocite{*}` cites each.
    cited = {use.citekey for use in citation_uses(project)}
    written = path.read_text(encoding="utf-8", errors="replace")
    found = []
    for key, fields in read_entries(path).items():
        if key not in cited:
            continue
        opens = re.search(r"^@\w+\s*\{\s*" + re.escape(key) + r"\s*,", written, re.MULTILINE)
        at = opens.start() if opens else 0
        for name, value in fields.items():
            if name in UNPRINTED or not value:
                continue
            # The field where it is written: on a line of its own, or after the key or another
            # field on the entry's line.
            field = re.compile(r"(?:^|[{,])[ \t]*" + re.escape(name) + r"[ \t]*=", re.M | re.I)
            seen = field.search(written, at)
            line = written.count("\n", 0, seen.end() if seen else at) + 1
            found.append(Elsewhere(path, value, lambda name=name, key=key: say(
                "the {field} of @{key}", field=name, key=key), line))  # fmt: skip
    return found


def _artefacts_elsewhere(rules: Rules, where: Elsewhere, totals: dict) -> Report:
    """The rules marked `elsewhere`: a word that counts in any case in the manuscript counts
    here in capitals only."""
    report = Report()
    for rule, match in artefacts_in(rules, where.text, manuscript=False):
        totals["artefacts"] += 1
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="model-artefact",
                message=say("{found} in {where} — {why}", found=repr(cut(match.group(0), 60)),
                            where=where.named(), why=rule["why"]),
                path=where.path,
                line=where.line,
                context=_context(where.text, match.start(), match.end()),
                hint="remove it; this cannot appear in a submitted manuscript",
                **_keyed(rule, match, where.text, None),
            )
        )
    return report


def _phrases(rules: Rules, path: Path, text: str, prose: str, totals: dict) -> Report:
    report = Report()
    for rule in rules.phrases:
        for seen, match in enumerate(re.finditer(rule["pattern"], prose)):
            # Counted before the cap, reported after it. The count is the whole point of
            # this gate — G6 measures rate, not presence — and breaking out of the loop
            # before incrementing made `writing_phrases` stop at four however often a
            # phrase actually appeared, which understates exactly the papers it should
            # flag hardest.
            totals["phrases"] += 1
            if seen >= 3:  # a few examples make the point; a list of forty does not
                continue
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="ai-phrasing",
                    severity=WARN,
                    message=say("{rule}: {why}", rule=rule["id"], why=rule["why"]),
                    path=path,
                    line=_line_of(text, match),
                    context=_context(prose, match.start(), match.end()),
                    hint="rewrite, or keep it deliberately",
                    **_keyed(rule, match, text, path),
                )
            )
    return report


#: The end of a line with nothing on the next: where one paragraph stops for a residue rule.
_BLANK_LINE = re.compile(r"\n[ \t\r]*(?=\n)")


def _paragraphs(text: str) -> list[tuple[int, int]]:
    """Where each paragraph of `text` begins and ends, so that "as suggested by" closing one
    and "Reviewer 2" opening the next are not read as one phrase."""
    spans, start = [], 0
    for blank in _BLANK_LINE.finditer(text):
        spans.append((start, blank.start()))
        start = blank.end()
    return [*spans, (start, len(text))]


def residue_in(
    rules: Rules, text: str, said: list[tuple[int, int]] | None = None, *, listed: bool = False
) -> Iterator[tuple[dict, re.Match[str]]]:
    """Each place in `text` that speaks to the reviewers or to a model, with the rule that
    found it: read a paragraph at a time, less what the rule's exemptions cover and the
    places `said` already, an artefact's. The rules that point at this manuscript are tried
    first, so that a place two rules find is said once, and as the stricter. `listed` where
    the document sets out an algorithm or a listing, whose lines its text points at: a rule
    marked `unless_listed`, lines in brackets with nothing to say whose, is not tried."""
    taken: list[tuple[int, int]] = list(said or ())
    paragraphs = _paragraphs(text)
    for rule in sorted(rules.residue, key=lambda rule: not rule.get("self_reference")):
        if listed and rule.get("unless_listed"):
            continue
        pattern = re.compile(rule["pattern"])
        exempt = [
            span
            for expression in rule.get("exempt", ())
            for span in _spans(re.compile(expression), text)
        ]
        for start, end in paragraphs:
            for match in pattern.finditer(text, start, end):
                if any(left <= match.start() < right for left, right in exempt):
                    continue
                if any(left < match.end() and match.start() < right for left, right in taken):
                    continue
                taken.append(match.span())
                yield rule, match


def _residue(
    rules: Rules,
    path: Path,
    text: str,
    prose: str,
    totals: dict,
    submission: bool,
    algorithms: list[tuple[int, int]] | None = None,
) -> Report:
    """Every residue, each reported: one "as requested by Reviewer 2" is enough. Not where
    an artefact was found, "Here is the revised Methods", which fails already, nor in an
    algorithm, whose lines are no prose. `algorithms` is None in a document that sets out no
    algorithm and no listing, and otherwise where the file's algorithms run."""
    report = Report()
    said = [match.span() for _rule, match in artefacts_in(rules, text, manuscript=True)]
    said += algorithms or []
    for rule, match in residue_in(rules, prose, said, listed=algorithms is not None):
        totals["residue"] += 1
        binds = bool(rule.get("self_reference"))
        if binds:
            hint = ("say it in the response to the reviewers, and here only what the paper reports"
                    if submission else
                    "say it in the response to the reviewers, and here only what the paper "
                    "reports; it fails at submission")  # fmt: skip
        else:
            hint = "say it in the response to the reviewers, unless the paper is about peer review"
        shown = cut(" ".join(match.group(0).split()), 60)
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="revision-residue",
                severity=FAIL if binds and submission else WARN,
                message=say("{found} — {why}", found=repr(shown), why=rule["why"]),
                path=path,
                line=_line_of(text, match),
                context=_context(prose, match.start(), match.end()),
                hint=hint,
                **_keyed(rule, match, text, path),
            )
        )
    return report


#: A work in a citation by author and year whose author is an organisation, which is no one
#: name: "World Health Organization, 2020", "Centers for Disease Control and Prevention,
#: 2019". Three words with a capital or more, joined by spaces and the few words in lower
#: case that join them, which are not counted, and a comma before the year. A word in lower
#: case is no word of the name, so that within the name none is read two ways; and three
#: words, where people are one name or two joined by "and" or "&" with no comma between,
#: so that no work is read both as people's and as an organisation's: within a bracket of
#: many works, each read two ways was 2^k readings to try (round 1 of #621). Two words and
#: a year, "(Fall Semester, 2020)", are no citation. `_names_its_authors` holds the rest to
#: capitals.
_JOINING = r"(?:of|for|and|on|the|in|&)"
_ORGANISATION_WORD = r"(?![a-z])[^\W\d_]+(?:-[^\W\d_]+)*"
_ORGANISATION = (
    rf"{_ORGANISATION_WORD}(?:\s+(?:{_JOINING}\s+)*{_ORGANISATION_WORD}){{2,}}"
    rf"\s*,\s*{_CITED_YEAR}(?:\s*,\s*{_CITED_YEAR})*"
)
#: A month cut short, which a date in brackets names where a citation names its author:
#: "(Jan 2020)", "(Dec. 2019)" (round 1 of #621). "May" is a month in full.
_SHORT_MONTHS = frozenset(
    {"jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec"}
)
_ONE_WORK = rf"{_CITED_BEFORE}(?:{_ONE_CITED}|{_ORGANISATION})"
#: A citation by author and year typed in brackets, as the earlier-papers check reads one
#: (`gates.recycling`), each of its works by people or by an organisation.
_TYPED_AUTHOR_YEAR = re.compile(rf"\(\s*{_ONE_WORK}(?:\s*;\s*{_ONE_WORK})*\s*\)")
_JOINING_WORD = re.compile(rf"(?<![^\W\d_]){_JOINING}(?![^\W\d_])")


def _names_its_authors(cited: str) -> bool:
    """Whether a match of `_TYPED_AUTHOR_YEAR` names its authors, as `_is_author_year` holds
    one by people to it: each name with a capital, no month among them, in full or cut
    short, and no date opened by a word like "since". The words that join an
    organisation's name are none of it."""
    if any(word.casefold() in _SHORT_MONTHS for word in _LETTERS.findall(cited)):
        return False
    return _is_author_year(_JOINING_WORD.sub(" ", cited))


def typed_citations(text: str) -> list[int]:
    """Where each citation typed as text starts, in a paper whose citations are not pandoc's:
    a bracketed run of numbers, "[12]" or "[3, 5-7]", as G7's census reads one, and not an
    interval after its value, "64 [55-72]"; and one by author and year in brackets, "(Smith
    et al., 2020)" or "(World Health Organization, 2020)". Not "(2020)", "(in 2020)", "(n =
    2020)" or "(p < 0.05)", which cite nothing."""
    from manuscript_guard.audit import _intervals
    from manuscript_guard.auditing.references import marker_spans

    found = [start for start, _end, _written, _numbers in marker_spans(text, _intervals(text))]
    found += [m.start() for m in _TYPED_AUTHOR_YEAR.finditer(text)
              if _names_its_authors(m.group())]  # fmt: skip
    return sorted(found)


def citation_starts(text: str) -> list[int]:
    """Where each citation of a Markdown text starts, as an unsupported appeal is judged
    against them: its pandoc citations, bracketed and narrative, and those typed as text
    (`typed_citations`). A LaTeX document's printed view writes its citation commands as
    pandoc's, so they are found here too. G12 reads a package's citation with it."""
    cited = [m.start() for m in bracketed(text)]
    cited += [m.start() for m in NARRATIVE.finditer(text)]
    return cited + typed_citations(text)


def _vague(
    rules: Rules, path: Path, text: str, prose: str, totals: dict, cited: list[int] | None = None
) -> Report:
    """Unsupported appeals to authority, judged against where the citations actually are:
    `cited` where a LaTeX file's citation commands stand, a Markdown file's found here, its
    pandoc citations and those typed as text (`typed_citations`): in a paper not written
    with manuscript-guard, a .docx `audit` converts among them, its typed citations are its
    citations (corpus round, 2026-11-10)."""
    report = Report()
    if cited is None:
        cited = citation_starts(text)

    for rule in rules.vague:
        for match in re.finditer(rule["pattern"], prose):
            if any(abs(position - match.start()) <= CITATION_WINDOW for position in cited):
                continue
            totals["vague"] += 1
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="vague-attribution",
                    severity=WARN,
                    message=say("{found} with no citation nearby", found=repr(match.group(0))),
                    path=path,
                    line=_line_of(text, match),
                    context=_context(prose, match.start(), match.end()),
                    hint="cite the studies, or name who argues it and cite them",
                    **_keyed(rule, match, text, path),
                )
            )
    return report


def _density(rules: Rules, corpus: list[tuple[Path, str, str]], words: int) -> Report:
    """Rates over the whole manuscript, because cadence is a property of the whole."""
    report = Report()
    if words < 200:
        return report.with_counts(density_checked=0)

    joined = "\n".join(prose for _path, _text, prose in corpus)
    checked = 0

    for rule in (*rules.density, *rules.structure):
        checked += 1
        hits = _hits(rule, joined)
        rate = 1000 * len(hits) / words
        if rate <= rule["per_1000"]:
            continue
        sample = sorted({h.group(0).strip().lower() for h in hits})[:8]
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="ai-cadence",
                severity=WARN,
                message=say(
                    "{rule}: {count} in {words} words ({rate} per 1000, threshold {threshold})",
                    rule=rule["id"], count=len(hits), words=words, rate=format(rate, ".1f"),
                    threshold=rule["per_1000"],
                ),  # fmt: skip
                context=", ".join(sample) if sample else None,
                hint=rule["why"],
                # A rate over the whole prose: its rule alone, and no sentence (`keys`).
                subject=rule["id"],
            )
        )

    return report.with_counts(density_checked=checked)


def _hits(rule: dict, joined: str) -> list[re.Match[str]]:
    """A rate rule's occurrences in the prose: its terms, its pattern or its verbs, less
    those inside an exemption. Exemptions apply to every kind of rule: a technical sense of
    a flagged word, and a legitimate structural use of a flagged construction."""
    spans = [
        span
        for expression in rule.get("exempt", [])
        for span in _spans(re.compile(expression), joined)
    ]
    if rule.get("in_tables") is False:
        spans += _table_spans(joined)
    if "terms" in rule or "verbs" in rule:
        words = rule.get("terms") or rule["verbs"]
        pattern = re.compile(r"(?i)\b(?:" + "|".join(re.escape(w) for w in words) + r")\b")
    else:
        pattern = re.compile(rule["pattern"])
    return [
        m
        for m in pattern.finditer(joined)
        if not any(start <= m.start() < end for start, end in spans)
    ]


def _table_spans(text: str) -> list[tuple[int, int]]:
    """Where the tables of `text` stand, a run of their lines as one span: what a rate with
    `in_tables: false` does not count."""
    from manuscript_guard.text.tables import table_lines

    lines = text.split("\n")
    starts = [0]
    for line in lines:
        starts.append(starts[-1] + len(line) + 1)
    spans: list[tuple[int, int]] = []
    for number in sorted(table_lines(text)):
        if spans and spans[-1][1] == starts[number]:
            spans[-1] = (spans[-1][0], starts[number + 1])
        else:
            spans.append((starts[number], starts[number + 1]))
    return spans


def _spans(pattern: re.Pattern[str], text: str) -> list[tuple[int, int]]:
    return [(m.start(), m.end()) for m in pattern.finditer(text)]
