"""What a finding's record says once a wording it asks for was taken in the text, or refused there.

**Taking it is the answer.** The finding gets the `resolution` that `import` gives one accepted in
Word, with where it was done in its first words, by which the statement on how AI was used counts it
(`gates.ai_use.TAKEN`). A finding that asks for several wordings has its answer with the first that
is taken, and each decided after that is said in the same answer. Its first words are others while
every wording in it is the author's own (`OWN_HERE`): nothing of the reader's was taken.

**Refusing it is one only with a reason**, as in Word: turning down a wording does not say what is
wrong with the finding. The reason is the finding's `overridden`, with the author who gives it.

An answer that says anything else is somebody's own, and stays: it is taken back first
(`review --answer --take-back`). Nor is a record written to that no longer reads as it was sealed,
or no longer asks for the wording the person was shown.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date
from typing import Any

from manuscript_guard.answering.finding import KEYS, Answer, _answered
from manuscript_guard.answering.points import PointRefusedError, _read
from manuscript_guard.gates.ai_use import TAKEN_HERE
from manuscript_guard.said import say
from manuscript_guard.suggestions import Edit, _quoted

#: How a person took a wording that they changed: the end of its sentence.
IN_PART, IN_THEIR_WORDS = ", taken in part", ", in the author's own words"
#: What an answer begins with that the statement on how AI was used does not count.
OWN_HERE = "Edited in the text after what"


def open_to(finding: Mapping[str, Any], edit: Edit) -> bool:
    """Whether `edit` can still be decided: its finding has no answer, or one that says of its
    other wordings alone that they were taken here."""
    held = _words(finding)
    return not held or (held.startswith((TAKEN_HERE, OWN_HERE)) and _refusal(edit) not in held
                        and _taking(edit) not in held)  # fmt: skip


def accepted(typed: str, edit: Edit, words: str, how: str, today: date,
             refused: Iterable[Edit] = ()) -> str:  # fmt: skip
    """`typed`, the record that asks for `edit`, once it was taken: in these `words`, and `how` they
    differ from what was asked for. `refused` are the finding's others that were turned down: one
    that the record no longer asks for is left out."""
    held = _of(typed, edit)
    said = _words(held)
    own = how == IN_THEIR_WORDS
    if not said:
        said = (f"{OWN_HERE if own else TAKEN_HERE} {edit.author} suggested: "
                f"{_taking(edit)} {_quoted(words)}{how}.")  # fmt: skip
    else:
        said = _and(said, f"{_taking(edit)} {_quoted(words)}{how}")
        if not own and said.startswith(OWN_HERE):
            said = TAKEN_HERE + said.removeprefix(OWN_HERE)
    for other in refused:
        if _asks(held, other) and _refusal(other) not in said:
            said = _and(said, _refusal(other))
    return _with(typed, edit, said, today)


def has_one(typed: str, edit: Edit) -> bool:
    """Whether another wording of `edit`'s finding was taken here."""
    return bool(_words(_of(typed, edit)))


def turned_down(typed: str, edit: Edit, why: str | None, today: date) -> str:
    """The same once `edit` was refused, where another wording of its finding was taken."""
    reason = " ".join((why or "").split()).rstrip(".")
    said = _refusal(edit) + (f" ({reason})" if reason else "")
    return _with(typed, edit, _and(_words(_of(typed, edit)), said), today)


def left(typed: str, edit: Edit, fields: dict[str, Any]) -> str:
    """The same once the finding is left as it is, for the reason and by the author in `fields`."""
    _of(typed, edit)
    return _answered(typed, Answer(edit.finding, place=edit.place), fields)[0]


def _with(typed: str, edit: Edit, said: str, today: date) -> str:
    fields = {"resolution": said, "resolved_on": today}
    return _answered(typed, Answer(edit.finding, done=said, place=edit.place), fields,
                     over_taken=True)[0]  # fmt: skip


def _of(typed: str, edit: Edit) -> dict[str, Any]:
    """The finding that asks for `edit`, or `PointRefusedError` where it does no more, or has an
    answer of another kind."""
    from manuscript_guard.gates.review import reading_digest

    record = _read(typed.replace("\r\n", "\n"))[1]
    findings = record.get("findings") or []
    held = findings[edit.place - 1] if edit.place <= len(findings) else {}
    if record.get("reading_sha256") != reading_digest(record) or not _asks(held, edit):
        raise PointRefusedError(say(
            "the record of {finding} is not the one this wording was read in: ask for the round's "
            "wordings again", finding=edit.finding))  # fmt: skip
    if not open_to(held, edit):
        raise PointRefusedError(say(
            "{finding} has its answer already; take that back first", finding=edit.finding))
    return held


def _asks(finding: Mapping[str, Any], edit: Edit) -> bool:
    """Whether `finding` asks for `edit`, in the same words and at the same place."""
    asks = (finding.get("edits") or [])[edit.index - 1 : edit.index]
    return (finding.get("id") == edit.finding and bool(asks)
            and (asks[0]["old"], asks[0]["new"]) == (edit.old, edit.new))  # fmt: skip


def _words(finding: Mapping[str, Any]) -> str:
    done, left = (str(finding.get(key) or "").strip() for key in (KEYS[0], KEYS[2]))
    return left or done


def _and(said: str, more: str) -> str:
    return f"{said.rstrip().removesuffix('.')}; {more}."


def _taking(edit: Edit) -> str:
    return f"{_quoted(edit.old)} now reads"


def _refusal(edit: Edit) -> str:
    return f"the edit to {_quoted(edit.old)} was refused"


__all__ = ["IN_PART", "IN_THEIR_WORDS", "OWN_HERE", "accepted", "has_one", "left", "open_to",
           "turned_down"]  # fmt: skip
