"""What nothing checks, for a co-author's reading view, in the margin.

DESIGN.md, "A co-author reads the paper where its checks are", PR 3c (Basile's choices of
2026-12-18). Each sentence of the Results and the Discussion, the supplement's with the
paper's, that claims and rests on neither a result nor a citation: the sentences G8 counts
(`interpretation-sentences`) and `explain` lists, found by G8's own reading
(`gates/interpretation.read_paper`). Its record says which of the two it is in and its words
of the claim ladder with their rungs, and any that negates, hedges or limits them, so that a
co-author knows why nothing checks it and that
whether it follows from the results is their own judgement. The label counts them in the
amber of a number nobody checked, not in the red of what is wrong: G8 counts them as a note.
"""

from __future__ import annotations

from pathlib import Path

from manuscript_guard.checking.placing import Rest


def argued(project, texts: dict[Path, str]) -> list[Rest]:
    """Each sentence G8 counts, where it stands in `texts`. Nothing where G8 cannot read the
    paper, as `explain` lists nothing then."""
    from manuscript_guard import claims
    from manuscript_guard.checking.placing import _span_of
    from manuscript_guard.contracts import Unreadable
    from manuscript_guard.contracts._schema import ContractError
    from manuscript_guard.gates.interpretation import read_paper

    try:
        found = [one for one in read_paper(project).found if not one.rests]
    except (Unreadable, ContractError, OSError):
        return []
    rungs = claims.lists().rungs
    rests: list[Rest] = []
    for one in found:
        path = Path(one.path).resolve()
        span = _span_of(texts.get(path, ""), one.line, one.sentence)
        if span is None:
            continue
        read = claims.readable(one.sentence)
        # A negation, a hedge or a limit with the words of the ladder: "was not associated"
        # claims no association, and the page says so (round 1 of #1175).
        words = [{"word": word, "rung": rungs[kind]} if isinstance(kind, int)
                 else {"word": word, "kind": kind}
                 for word, kind in claims.claim_words(read, 0, len(read))]  # fmt: skip
        rests.append(Rest(path, *span, {"id": len(rests), "kind": "argued", "part": one.part,
                                        "words": words}))  # fmt: skip
    return rests
