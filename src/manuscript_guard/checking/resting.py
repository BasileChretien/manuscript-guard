"""What each passage of the paper rests on, for a co-author's reading view, beside it in the margin.

DESIGN.md, "A co-author reads the paper where its checks are": after the numbers and the items,
the view says what the rest of the text rests on. The literature first (PR 3a, Basile's choices
of 2026-12-18): each sentence that cites a work, with the works it cites, the passage the project
recorded as supporting it or none, and each quotation it holds. Beside a passage and a quotation
is G7's word on it, found in the work's stored copy or not, and beside a passage a person's
judgement of it, which the page leaves out where it asks its co-author about the sentence
(`reading.Paper.payload`), since that would give them the answer before they read.

The sentences are G7's own (`gates/passages.survey_of`), cut as the co-author's items cut them,
and each is found where it stands by the placing's cut of the same files (`placing.sentences`),
at its paragraph's line and in its words: a sentence written twice is marked twice, each where it
is. What G7 says comes from the stored copies on the computer that makes the page.
"""

from __future__ import annotations

from pathlib import Path

from manuscript_guard.checking.placing import Rest, sentences
from manuscript_guard.literature.passages import (
    ABSENT,
    DOES_NOT,
    NO_SOURCE,
    NOT_HERE,
    PARTLY,
    SUPPORTS,
    UNREADABLE,
    VERIFIED,
)

#: What a co-author reads of G7's finding on a passage.
PASSAGE_FOUND = {
    VERIFIED: "found in the work's stored copy",
    ABSENT: "not found in the work's stored copy",
    NO_SOURCE: "not looked for: no copy of the work is stored",
    UNREADABLE: "not looked for: no stored copy of the work can be read",
    NOT_HERE: ("not looked for: the work's copy is kept out of git and was not on the computer "
               "that made this page"),  # fmt: skip
}
#: Whether G7 found a passage or a quotation in a stored copy, did not, or did not look: the
#: page draws the second apart.
FOUND, ABSENT_HERE, NOT_LOOKED = "found", "absent", "not looked for"
#: What a co-author reads of a person's judgement of a passage.
JUDGED = {
    SUPPORTS: "judged to support the sentence",
    PARTLY: "judged to support the sentence in part",
    DOES_NOT: "judged not to support the sentence",
}


def literature(project, texts: dict[Path, str]) -> list[Rest]:
    """Each sentence of `texts` that cites a work, where it stands, with what the page shows of
    it: the works, each with its passages, and the sentence's quotations."""
    from manuscript_guard.checking.produce import (
        CITED_FIELDS,
        _bib_records,
        _rows_for,
        claim_identifier,
    )
    from manuscript_guard.gates.passages import survey_of
    from manuscript_guard.text.masking import blank_comments

    survey, _report = survey_of(project)
    where: dict[tuple[Path, int, str], list[tuple[int, int]]] = {}
    for path, text in texts.items():
        for line, sentence, start, end in sentences(blank_comments(text)):
            where.setdefault((path, line, sentence), []).append((start, end))
    records = _bib_records(project)
    quoted = _quotations(project, texts, records)
    # The claims that show each passage: a person's judgement of it is left out wherever a
    # page asks one of them, by whichever sentence it is shown (`reading.Paper.payload`).
    claims: dict[int, set[str]] = {}
    for index, cited in enumerate(survey.sentences):
        for one in cited.keys:
            for checked in survey.of(index, one):
                claims.setdefault(checked.passage.number, set()).add(claim_identifier(cited))
    used: dict[tuple[Path, int, str], int] = {}
    rests: list[Rest] = []
    for index, cited in enumerate(survey.sentences):
        key = (cited.path.resolve(), cited.line, " ".join(cited.text.split()))
        nth = used.get(key, 0)
        used[key] = nth + 1
        if nth >= len(where.get(key, ())):
            continue
        start, end = where[key][nth]
        works = [{"key": one, "rows": _rows_for(records.get(one, {}), CITED_FIELDS),
                  "passages": [_passage(checked, claims) for checked in survey.of(index, one)]}
                 for one in cited.keys]  # fmt: skip
        record = {"id": len(rests), "kind": "cites", "works": works,
                  "quotations": quoted.get(key, [])}  # fmt: skip
        rests.append(Rest(key[0], start, end, record))
    return rests


def _passage(checked, claims: dict[int, set[str]]) -> dict:
    """A passage as the page shows it: its words and locator, G7's word on it, and a person's
    judgement where one is recorded; with the claims that show it, which the page leaves out."""
    passage = checked.passage
    found = PASSAGE_FOUND.get(checked.found, checked.found)
    state = (FOUND if checked.found == VERIFIED
             else ABSENT_HERE if checked.found == ABSENT and checked.looked_in
             else NOT_LOOKED)  # fmt: skip
    if checked.found == ABSENT and not checked.looked_in:
        found = f"not looked for: {checked.why}" if checked.why else found
    elif checked.found == NO_SOURCE and checked.why:
        found = f"not looked for: {checked.why}"
    judged = JUDGED.get(passage.support or "", "")
    if judged and passage.judged_by:
        judged += f", by {passage.judged_by}"
    if judged and passage.judged_on:
        judged += f" on {passage.judged_on}"
    return {"passage": passage.passage, "locator": passage.locator, "found": found,
            "state": state, "judged": judged,
            "claims": sorted(claims.get(passage.number, ()))}  # fmt: skip


def _quotations(project, texts: dict[Path, str],
                records: dict[str, dict[str, str]]) -> dict[tuple[Path, int, str], list[dict]]:
    """Each quotation of `texts` as the page shows it, by each sentence it stands in: its words
    and G7's word on it (`quotations.held_to`)."""
    from manuscript_guard.gates.quotations import ABSENT as NOT_IN
    from manuscript_guard.gates.quotations import FOUND as HELD
    from manuscript_guard.gates.quotations import held_to, quotations_in
    from manuscript_guard.literature.away import away

    sources = project.path("literature") / "sources"
    kept = away(project).keys
    read: dict[Path, str | None] = {}
    out: dict[tuple[Path, int, str], list[dict]] = {}
    for path, text in texts.items():
        for quotation in quotations_in(text):
            held = held_to(sources, quotation, read, kept)
            found = _quotation_word(held, ", ".join(_named(records, key) for key in held.keys))
            state = (FOUND if held.state == HELD else ABSENT_HERE if held.state == NOT_IN
                     else NOT_LOOKED)  # fmt: skip
            for sentence in quotation.sentences:
                out.setdefault((path, quotation.line, sentence), []).append(
                    {"quote": quotation.quote, "found": found, "state": state})
    return out


def _quotation_word(held, works: str) -> str:
    """What a co-author reads of G7's finding on a quotation, `works` naming the works of
    `held.keys`."""
    from manuscript_guard.gates.quotations import ABSENT as NOT_IN
    from manuscript_guard.gates.quotations import FOUND as HELD
    from manuscript_guard.gates.quotations import NOT_HERE as AWAY

    if held.state == HELD:
        return f"found in the stored copy of {works}"
    if held.state == NOT_IN:
        return f"not found in the stored copy of {works}"
    if held.state == AWAY:
        return (f"not looked for: a copy of {works} is kept out of git and was not on the "
                "computer that made this page")  # fmt: skip
    if held.abstract_only:
        return "not looked for: only the abstracts of the works it cites are stored"
    return "not looked for: no stored copy of a work it cites can be read"


def _named(records: dict[str, dict[str, str]], key: str) -> str:
    """How the page names a work in what G7 says of a quotation: by its title, as the works it
    cites are listed above it, or by its key where `references.bib` gives none."""
    from manuscript_guard.checking.produce import CITED_FIELDS, _rows_for

    return dict(_rows_for(records.get(key, {}), CITED_FIELDS[:1])).get("Reference") or f"@{key}"
