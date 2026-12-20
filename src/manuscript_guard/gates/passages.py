"""G7: a cited statement's supporting passage is in the work it cites.

`literature/passages.yaml` holds, for a sentence that cites a work, the passage of that work
that supports it (`literature/passages.py`). Each passage is looked for in the work's stored
files, word for word, with words left out read as a quotation in the prose reads them. One
that is in none of them fails (`passage-not-in-source`): it was retyped, or remembered, or
taken from another paper. One whose work has no stored copy that can be read is a warning
(`passage-unchecked`), and one of fewer than four words shows only that the words are
somewhere in the work (`passage-too-short`). A passage whose sentence is no longer in the
manuscript, or no longer cites the work, is stale, and a note says so and which sentence it
may now be (`passage-stale`).

A person's judgement of it: a model's name may not sign it (`judgement-not-human`), a passage
judged not to support its sentence fails from internal-review (`passage-does-not-support`),
and one judged to support it in part is a warning (`passage-partly-supports`).

A passage found in its work, whose sentence the manuscript still has, is held to how strongly
that sentence claims (`claims.compare_pair`, the passage read as the source): a hedge, a
limit or a negation of the work's dropped, a word moved up the ladder ("was associated with"
made "increases") or a negation new is a warning (`passage-claim-stronger`), and so is a
move both ways (`passage-claim-moved`), at every stage (D2.1 of 2026-11-06). A sentence that
`compare_pair` reads as claiming less than its work says nothing; one that drops a word of a
higher rung and keeps the lowest is read as moved. The person's judgement is read as before,
and does not change what is said here (D2.2).

The sentences that cite and carry no passage of any work they cite are counted: one note
while drafting, one warning from internal-review, never a failure, since a citation of the
software used or of where a method comes from needs no passage (Basile, 2026-10-20).
`manuscript-guard passages --missing` lists them.
"""

from __future__ import annotations

from pathlib import Path

from manuscript_guard import claims
from manuscript_guard.checking.produce import CitedSentence, cited_sentences, citing_document
from manuscript_guard.contracts._schema import read_text
from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import INFO, WARN, Finding, Report
from manuscript_guard.gates.numbers import source_files
from manuscript_guard.literature.passages import (
    ABSENT,
    CHANGED,
    DOES_NOT,
    NO_SOURCE,
    NOT_HERE,
    PARTLY,
    PASSAGES_FILE,
    UNCITED,
    UNREADABLE,
    VERIFIED,
    Checked,
    Passage,
    Survey,
    passage_words,
    read_passages,
    survey,
)
from manuscript_guard.policy import DRAFTING, INTERNAL_REVIEW, stage_index
from manuscript_guard.said import say
from manuscript_guard.text.reader import LATEX, manuscript_format

GATE = "G7"
#: The fewest words a passage holds for it to say more than that its words are in the work.
WORDS = 4
#: The code each way `claims.compare_pair` tells a cited sentence claims against its passage
#: is given: a negation gone or new turns the claim round, which says more than the work did,
#: as `communicate check` reads it. A claim made weaker is in none of them.
CLAIM_CODES = {
    claims.STRONGER: "passage-claim-stronger",
    claims.NEGATION: "passage-claim-stronger",
    claims.MOVED: "passage-claim-moved",
}
#: How each way is said, of the sentence against the passage.
_CLAIM_LEADS = {
    claims.STRONGER: say("the sentence claims more than the passage does"),
    claims.NEGATION: say("the sentence may say the opposite of what the passage says"),
    claims.MOVED: say("how strongly the sentence claims differs from the passage, and which way "
                      "cannot be told"),
}  # fmt: skip


def survey_of(project: Project) -> tuple[Survey, Report]:
    """The manuscript's cited sentences and the project's passages, matched and looked for,
    with what stopped the passages file being read."""
    from manuscript_guard.literature.away import away

    passages, report = read_passages(project.path("literature"))
    documents = citing_documents(project)
    sources = project.path("literature") / "sources"
    kept = away(project).keys
    return survey(sources, cited_sentences(documents), passages, kept), report


def citing_documents(project: Project) -> list:
    """Each manuscript file as G7 reads it for its cited sentences (`citing_document`). A
    LaTeX manuscript's documents are read as they print (`printed_of`), a citation `[@key]`,
    and each sentence is placed back at its `.tex` file's line, one document a file (step
    8)."""
    folder = project.path("manuscript")
    if manuscript_format(folder) != LATEX:
        return [citing_document(path, read_text(path)) for path in source_files(folder)]
    from manuscript_guard.text.latex.printed import printed_of

    documents = []
    for part in (False, True):
        view = printed_of(folder, supplementary=part)
        _path, body, sentences = citing_document(folder, view.text)
        by_file: dict[Path, list] = {}
        for line, sentence in sentences:
            where = view.place_line(line)
            if where is not None:
                source, placed = where
                by_file.setdefault(folder / source.path, []).append((placed, sentence))
        documents += [(path, body, found) for path, found in by_file.items()]
    return documents


def current_judges(project: Project) -> list[str]:
    """Who judged a passage of a sentence the manuscript has, by a person's name: those
    `passages_judged` counts, matched as `survey` matches them, and no source read (round 2
    of #374: the names of stale judgements were given beside a count that left them out)."""
    from manuscript_guard.gates.literature import _MODEL_NAME
    from manuscript_guard.literature.passages import Belonging

    passages, _report = read_passages(project.path("literature"))
    judged = [passage for passage in passages if passage.support is not None
              and not _MODEL_NAME.search(passage.judged_by or "")]  # fmt: skip
    if not judged:
        return []
    belonging = Belonging(judged)
    documents = citing_documents(project)
    return sorted({str(passage.judged_by) for cited in cited_sentences(documents)
                   for key in cited.keys for passage in belonging.of(cited, key)})  # fmt: skip


def check_passages(project: Project, stage: str = DRAFTING) -> Report:
    """Each passage held to its source and its sentence, and the statements with none counted."""
    found, report = survey_of(project)
    path = project.path("literature") / PASSAGES_FILE
    for checked in found.passages:
        report = report.with_findings(*_findings(checked, path))
    statements = found.statements
    carrying = sum(found.carries(index) for index, _cited in statements)
    missing = len(statements) - carrying
    if missing:
        due = stage_index(stage) >= stage_index(INTERNAL_REVIEW)
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="statements-without-passage",
                severity=WARN if due else INFO,
                message=say(
                    "cited statements with no passage of a work they cite: {missing} of {count}",
                    missing=missing,
                    count=len(statements),
                ),
                path=path,
                hint=say(
                    "`manuscript-guard passages --missing` lists them; record in "
                    "literature/{file} the words of the cited work that support each, "
                    "copied from its stored source. A citation of software, or of where a method "
                    "comes from, needs none",
                    file=PASSAGES_FILE,
                ),
            )
        )
    checked = found.passages
    return report.with_counts(
        cited_statements=len(statements),
        cited_statements_with_passage=carrying,
        passages_verified=sum(c.found == VERIFIED for c in checked),
        passages_failed=sum(c.found == ABSENT for c in checked),
        passages_unchecked=sum(c.found in (NO_SOURCE, UNREADABLE) for c in checked),
        passages_not_here=sum(c.found == NOT_HERE for c in checked),
        passages_stale=sum(c.stale is not None for c in checked),
        # A judgement of the words the manuscript has, by a person: neither one of a stale
        # passage nor one a model's name signs (round 1 of #374).
        passages_judged=sum(_judged_now(c) for c in checked),
    )


def _judged_now(checked: Checked) -> bool:
    """Whether a passage holds a person's judgement of the sentence the manuscript has."""
    from manuscript_guard.gates.literature import _MODEL_NAME

    judge = checked.passage.judged_by or ""
    return (checked.passage.support is not None and checked.stale is None
            and not _MODEL_NAME.search(judge))  # fmt: skip


def _findings(checked: Checked, path: Path) -> list[Finding]:
    """What G7 says of one passage."""
    passage = checked.passage
    found: list[Finding] = []
    context = passage.passage[:140]
    if checked.found == ABSENT:
        found.append(Finding(
            gate=GATE,
            code="passage-not-in-source",
            message=say(
                "{passage}: the passage is not in the stored source of @{citekey}{files}; {why}"
                if checked.why else
                "{passage}: the passage is not in the stored source of @{citekey}{files}",
                passage=passage.named, citekey=passage.citekey, why=checked.why,
                files=f" ({', '.join(checked.looked_in)})" if checked.looked_in else "",
            ),
            path=path,
            context=context,
            hint="copy the words from the stored source rather than retyping them, marking "
            "words left out with [...]; or cite the work that says them",
        ))  # fmt: skip
    elif checked.found == NOT_HERE:
        found.append(Finding(
            gate=GATE,
            code="passage-not-here",
            severity=INFO,
            message=say(
                "{passage}: the passage was not checked here: a copy of @{citekey} is recorded "
                "in literature/sources.yaml, kept out of git, and is not on this computer "
                "(looked in {files})"
                if checked.looked_in else
                "{passage}: the passage was not checked here: a copy of @{citekey} is recorded "
                "in literature/sources.yaml, kept out of git, and is not on this computer",
                passage=passage.named, citekey=passage.citekey, files=checked.looked_in,
            ),
            path=path,
            context=context,
            hint="on the computer that holds the copies, `check` holds the passage to it",
        ))  # fmt: skip
    elif checked.found in (NO_SOURCE, UNREADABLE):
        found.append(Finding(
            gate=GATE,
            code="passage-unchecked",
            severity=WARN,
            message=say(
                "{passage}: the passage could not be checked: no full text of @{citekey} is "
                "stored: {why}, which does not hold it"
                if checked.found == NO_SOURCE and checked.why else
                "{passage}: the passage could not be checked: no stored source of @{citekey}"
                if checked.found == NO_SOURCE else
                "{passage}: the passage could not be checked: {state} ({why})",
                passage=passage.named, citekey=passage.citekey, state=checked.found,
                why=checked.why,
            ),
            path=path,
            context=context,
            hint="store the work under literature/sources/, named by its citation key "
            "(`manuscript-guard sync-sources` copies it from Zotero)",
        ))  # fmt: skip
    if passage_words(passage.passage) < WORDS:
        found.append(Finding(
            gate=GATE,
            code="passage-too-short",
            severity=WARN,
            message=say(
                "{passage}: the passage holds {count} "
                "word(s), which shows only that they are somewhere in the work",
                passage=passage.named,
                count=passage_words(passage.passage),
            ),
            path=path,
            context=context,
            hint="copy the sentence of the work that says what the citing sentence says",
        ))  # fmt: skip
    found += _judged(checked, path)
    found += claimed(checked)
    if checked.stale is not None:
        found.append(_stale(checked, path))
    return found


def claimed(checked: Checked) -> list[Finding]:
    """How strongly each sentence a passage belongs to claims against it: a warning, on the
    sentence, where it claims more, may say the opposite or moved both ways, naming the words
    that moved; nothing where it claims as much, or less as `compare_pair` reads it.

    Only a passage found in its work's stored source is read. One that is not there fails
    already, and one that could not be checked is not yet known to be the work's words. A
    stale passage belongs to no sentence, and its note says so."""
    if checked.found != VERIFIED:
        return []
    found = []
    for sentence in checked.sentences:
        moved = claims.compare_pair(checked.passage.passage, sentence.text)
        if moved is not None and moved.code in CLAIM_CODES:
            found.append(_claim_finding(checked.passage, sentence, moved))
    return found


def _claim_finding(passage: Passage, sentence: CitedSentence, moved: Finding) -> Finding:
    # `compare_pair` says what moved after its lead, as `communicate check` reads it.
    parts = moved.message.split(": ", 1)[-1]
    return Finding(
        gate=GATE,
        code=CLAIM_CODES[moved.code],
        severity=WARN,
        message=say(
            "{passage}: {lead}: {moved}",
            passage=passage.named,
            lead=_CLAIM_LEADS[moved.code],
            moved=parts,
        ),
        path=sentence.path,
        line=sentence.line,
        context=" ".join(sentence.text.split())[:140],
        hint="keep the words that set how strongly the work claims: its hedges, its limits, "
        "its negations, and association where it found an association; or record the "
        "passage of the work that says what the sentence says. If the move is meant, nothing "
        "needs doing",
    )


def _judged(checked: Checked, path: Path) -> list[Finding]:
    """What G7 says of a person's judgement of a passage."""
    from manuscript_guard.gates.literature import _MODEL_NAME

    passage = checked.passage
    if passage.support is None:
        return []
    found: list[Finding] = []
    if _MODEL_NAME.search(passage.judged_by or ""):
        found.append(Finding(
            gate=GATE,
            code="judgement-not-human",
            message=say(
                "{passage}: {name} cannot judge whether a passage supports a sentence",
                passage=passage.named,
                name=repr(passage.judged_by),
            ),
            path=path,
            hint="an agent may draft the passage; a named person reads it against the "
            "sentence and records the judgement",
        ))  # fmt: skip
    if checked.stale is not None:
        # A judgement of words the manuscript no longer has: the stale note says so.
        return found
    if passage.support == DOES_NOT:
        found.append(Finding(
            gate=GATE,
            code="passage-does-not-support",
            message=say(
                "{passage}: {name} judged on {date} that "
                "the passage does not support the sentence",
                passage=passage.named,
                name=passage.judged_by,
                date=passage.judged_on,
            ),
            path=path,
            context=" ".join(passage.sentence.split())[:140],
            hint="reword the sentence to say what the work says, find the passage that "
            "supports it, or cite another work",
        ))  # fmt: skip
    elif passage.support == PARTLY:
        found.append(Finding(
            gate=GATE,
            code="passage-partly-supports",
            severity=WARN,
            message=say(
                "{passage}: {name} judged on {date} that "
                "the passage supports the sentence in part",
                passage=passage.named,
                name=passage.judged_by,
                date=passage.judged_on,
            ),
            path=path,
            context=" ".join(passage.sentence.split())[:140],
            hint="say in the sentence only what the work says, or cite the work that says the "
            "rest",
        ))  # fmt: skip
    return found


def _stale(checked: Checked, path: Path) -> Finding:
    """The note on a passage whose sentence the manuscript no longer has, or no longer cites
    its work."""
    passage = checked.passage
    if checked.stale == UNCITED:
        why = say("its sentence no longer cites @{citekey}", citekey=passage.citekey)
    elif checked.stale == CHANGED and checked.near is not None:
        shown = " ".join(checked.near.text.split())
        shown = shown if len(shown) <= 120 else shown[:117] + "..."
        why = say(
            "its sentence was reworded; it may now read {sentence} ({file}, paragraph at line "
            "{line})",
            sentence=repr(shown), file=checked.near.path.name, line=checked.near.line,
        )  # fmt: skip
    else:
        why = say(
            "no sentence of the manuscript citing @{citekey} reads so", citekey=passage.citekey
        )
    judged = (
        say(
            "; {name}'s judgement ({support}) was of the old words",
            name=passage.judged_by,
            support=passage.support,
        )
        if passage.support is not None else ""
    )  # fmt: skip
    return Finding(
        gate=GATE,
        code="passage-stale",
        severity=INFO,
        message=say(
            "{passage} belongs to no sentence: {why}{judged}",
            passage=passage.named,
            why=why,
            judged=judged,
        ),
        path=path,
        hint="write the sentence as the manuscript now has it, and read the passage against "
        "it again; or remove the entry",
    )
