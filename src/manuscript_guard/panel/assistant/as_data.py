"""What the person is asked before the assistant sends anything, as data for a front end to ask it.

The words are here so that every front end asks the same question; a front end in another language
goes by the `kind` and the field. Each document names its schema, in `contracts/schemas/`. A key is
never here: only the name of the variable it goes by.
"""

from __future__ import annotations

import json
from typing import Any

from manuscript_guard import __version__
from manuscript_guard.panel.as_data import goes
from manuscript_guard.panel.assistant.agreement import (
    CAN_BE_LEFT_OUT,
    CODE,
    HOLDS,
    KINDS,
    PERSON,
    Agreement,
    LetterAgreement,
)
from manuscript_guard.panel.custodian import leaves
from manuscript_guard.panel.plan import where_one_goes
from manuscript_guard.panel.providers import Model

SENDING = "manuscript-guard/assistant-sending/1"
LETTER = "manuscript-guard/assistant-letter/1"

NEVER = ("your data files",)
#: Basile, 2026-12-28, as the rest of the question.
CODE_CAN_HOLD = (
    "Code can hold things nobody meant to send: a password with no name beside it, a patient's "
    "initials, a server's name, data typed in the script. They would go too."
)
ASKED = ("You are asked once per conversation, and again if the provider, the model or its terms "
         "change.")  # fmt: skip
LETTER_IS = "the journal's letter, the reviewers' comments and your answers to them"
CONFIDENTIAL = (
    "Many journals treat the letter and the comments as confidential. Look at the journal's rules "
    "before you say yes."
)
LETTER_ASKED = "You are asked once for each round, and again for another provider."


def _to(model: Model, terms: Any) -> dict[str, Any]:
    provider = model.provider
    return {
        "provider": provider.name,
        "builtin": provider.builtin,
        "host": provider.host,
        "base_url": provider.base_url,
        "goes": goes(model),
        "where": where_one_goes(model),
        "key": None if provider.key_env is None else {"variable": provider.key_env},
        "terms": terms,
    }


def _written(document: dict[str, Any]) -> str:
    return json.dumps(document, indent=2, ensure_ascii=False)


def sending(agreement: Agreement) -> str:
    """What a conversation may send, to whom and on what terms."""
    model = agreement.model
    tools = {True: "yes", False: "no", None: "not-known"}[model.place.tools]
    by_person = {one.kind for one in agreement.left_out if one.by == PERSON}
    return _written({
        "schema": SENDING,
        "tool_version": __version__,
        "project": str(agreement.root),
        "model": model.reader,
        "to": _to(model, agreement.terms),
        "sends": [{"kind": kind, "says": KINDS[kind], "holds": HOLDS.get(kind)}
                  for kind in agreement.kinds],
        "left_out": [{"kind": one.kind, "says": KINDS[one.kind], "by": one.by, "why": one.why}
                     for one in agreement.left_out],
        "can_leave_out": [kind for kind in CAN_BE_LEFT_OUT
                          if kind in agreement.kinds or kind in by_person],
        "never": list(NEVER),
        "mind": CODE_CAN_HOLD if leaves(model) and CODE in agreement.kinds else None,
        "asked": ASKED,
        "tools": tools,
        "stops": list(agreement.stops),
        "fingerprint": agreement.fingerprint,
    })  # fmt: skip


def letter(agreement: LetterAgreement) -> str:
    """What a conversation may send of the journal's letter of one round, and to whom."""
    return _written({
        "schema": LETTER,
        "tool_version": __version__,
        "project": str(agreement.root),
        "model": agreement.model.reader,
        "to": _to(agreement.model, agreement.terms),
        "round": agreement.round,
        "sends": LETTER_IS,
        "mind": CONFIDENTIAL,
        "asked": LETTER_ASKED,
        "stops": list(agreement.stops),
        "fingerprint": agreement.fingerprint,
    })  # fmt: skip


__all__ = ["LETTER", "SENDING", "letter", "sending"]
