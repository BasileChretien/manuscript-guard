"""What the person says yes to before the assistant sends anything, held by a fingerprint.

They are asked once for each conversation (Basile, 2026-12-26), so the yes covers what is not yet
known: which parts of the paper the model will ask for. It is to one provider at its address, one
model, what the provider says it does with what it is sent, and the kinds of things that may go, in
the words they were asked in. `fingerprint` stands for all of these. Each turn works the agreement
out again and holds the yes to it (`refusal`), so that a provider pointed elsewhere, a model Ollama
now passes on, terms that changed or a custodian's signature withdrawn stops a conversation under
way.

The journal's letter has a yes of its own, for one round and one provider: many journals treat it
as confidential, whatever the paper's authors think of the provider.

What may go is a fixed list of kinds. The analysis code is on it, and can hold what nobody meant
to send, so the person can leave it out and still say yes to the rest (Basile, 2026-12-28).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from manuscript_guard.contracts.project import Project
from manuscript_guard.gates.revision import rounds
from manuscript_guard.panel.assistant.custodian import code_withheld, paper_withheld
from manuscript_guard.panel.ollama import located
from manuscript_guard.panel.plan import WAYS
from manuscript_guard.panel.providers import (
    ConfigError,
    Model,
    known_providers,
    named_model,
    passed_to,
    untold,
)
from manuscript_guard.panel.terms import terms_for

MESSAGES, PAPER, RESULTS = "messages", "paper", "results"
REFERENCES, PASSAGES, CODE = "references", "passages", "code"
#: The journal's letter: no kind of the conversation's yes.
LETTER = "letter"
#: What may go to the provider, each as the person is asked about it.
KINDS: Mapping[str, str] = {
    MESSAGES: "your messages",
    PAPER: "the paper",
    RESULTS: "its results",
    REFERENCES: "its references",
    PASSAGES: "the passages kept from cited works",
    CODE: "the analysis code",
}
#: What a kind holds that its name does not say, in the same question. What the paper holds is said
#: by Basile's decision of 2026-12-28; the figures' scripts, since `read_code` gives them as code.
HOLDS: Mapping[str, str] = {
    PAPER: "The paper holds its authors' names, the records of its reviews and its co-authors' "
           "comments too, since the checks quote them.",
    CODE: "The scripts that draw the figures are part of the code.",
}  # fmt: skip
#: The kinds a person can leave out and still have an assistant.
CAN_BE_LEFT_OUT = (CODE,)

PERSON, CUSTODIAN = "person", "custodian"


@dataclass(frozen=True)
class LeftOut:
    """A kind of thing that does not go, by whose word, and why in words."""

    kind: str
    by: str
    why: str


def _there(model: Model) -> tuple[str | None, str | None]:
    """The address that the Ollama here passes `model` on to, and its name there."""
    return model.place.remote or (None, None)


def _fingerprint(what: str, root: Path, model: Model, terms: Mapping[str, Any] | None,
                 *more: object) -> str:  # fmt: skip
    """What stands for a yes. The day the terms were read is no part of it: the same terms, read
    again, are what was agreed to."""
    provider = model.provider
    said = None if terms is None else {k: v for k, v in terms.items() if k != "read"}
    parts = [what, str(root), provider.name, provider.api, provider.base_url, passed_to(model),
             _there(model)[0], said, *more]  # fmt: skip
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Agreement:
    """What a conversation with `model` may send. `stops` says why it may send nothing. `folders`
    are those what goes is read from, and are no part of the yes."""

    root: Path
    model: Model
    terms: Mapping[str, Any] | None
    kinds: tuple[str, ...]
    left_out: tuple[LeftOut, ...] = ()
    stops: tuple[str, ...] = ()
    folders: tuple[Path, ...] = ()

    @property
    def fingerprint(self) -> str | None:
        """What a yes to this is given as, or None where there is nothing to say yes to. Each kind
        is held with what is said of it: a yes given before the question said more is none to it."""
        if self.stops:
            return None
        said = [[kind, KINDS[kind], HOLDS.get(kind)] for kind in self.kinds]
        return _fingerprint("assistant", self.root, self.model, self.terms, self.model.name,
                            _there(self.model)[1], said)  # fmt: skip


@dataclass(frozen=True)
class LetterAgreement:
    """What a conversation may send of the journal's letter of one round, to one provider. The
    model is not part of the yes: another one of the provider's reads it on the same terms, unless
    the Ollama here does not send the two to the same address."""

    root: Path
    model: Model
    terms: Mapping[str, Any] | None
    round: int
    stops: tuple[str, ...] = ()

    @property
    def fingerprint(self) -> str | None:
        if self.stops:
            return None
        return _fingerprint(LETTER, self.root, self.model, self.terms, self.round)


def chosen(project: Project, name: str) -> Model:
    """The model called `name`, `provider/model`, with where it runs. Ollama is asked for its own.
    Raises `ConfigError` for a name that is none of this paper's."""
    [model] = located([named_model(name, known_providers(project.paper))])
    return model


def _where_unknown(model: Model) -> str | None:
    """Why nothing is sent to a model until Ollama has said where it runs."""
    why = untold(model)
    if why is None:
        return None
    reason = why.replace(" it", f" {model.name}", 1)
    return (f"{reason[0].upper()}{reason[1:]}, so it is not known whether what {model.name} is "
            f"sent would stay on this machine. {WAYS.get(why, 'Ask again')}, or choose another "
            "model.")  # fmt: skip


def _no_tools(model: Model) -> str | None:
    if model.place.tools is not False:
        return None
    return no_tools(model)


def no_tools(model: Model) -> str:
    """What is said of a model that cannot use tools."""
    return (f"{model.name} cannot use tools, and the assistant reads the paper through them. "
            "Choose another model.")  # fmt: skip


def agreement(project: Project, name: str, *, leave_out: Collection[str] = ()) -> Agreement:
    """What a conversation with the model `name`, as `provider/model`, may send. Raises
    `ConfigError` for a name or a `paper.yaml` that cannot be used, or for a kind in `leave_out`
    that cannot be left out."""
    for kind in leave_out:
        if kind not in CAN_BE_LEFT_OUT:
            raise ConfigError(f"{kind!r} cannot be left out of what the assistant may send; "
                              f"what can is: {', '.join(CAN_BE_LEFT_OUT)}")  # fmt: skip
    model = chosen(project, name)
    # Of a model Ollama has said nothing of, that is said and not the custodian's rule, which it
    # may turn out not to need (as `panel.commands` says it).
    unknown = _where_unknown(model)
    withheld = None if unknown else paper_withheld(project, model)
    stops = tuple(why for why in (unknown, withheld, _no_tools(model)) if why)
    left_out: tuple[LeftOut, ...] = ()
    if CODE in leave_out:
        left_out = (LeftOut(CODE, PERSON, "you left it out"),)
    elif not stops and (why := code_withheld(project, model)):
        left_out = (LeftOut(CODE, CUSTODIAN, why),)
    kinds = tuple(kind for kind in KINDS if kind not in {one.kind for one in left_out})
    return Agreement(project.root, model, terms_for(model), kinds, left_out, stops,
                     project.folders)  # fmt: skip


def letter_agreement(project: Project, name: str, number: int) -> LetterAgreement:
    """What a conversation with the model `name` may send of the letter of round `number`."""
    model = chosen(project, name)
    missing = None
    if number not in {found for found, _path in rounds(project)}:
        missing = f"There is no round {number} of the journal's comments in this paper."
    unknown = _where_unknown(model)
    withheld = None if unknown else paper_withheld(project, model)
    stops = tuple(why for why in (missing, unknown, withheld) if why)
    return LetterAgreement(project.root, model, terms_for(model), number, stops)


def refusal(now: Agreement | LetterAgreement, agreed: str | None) -> str | None:
    """Why nothing may be sent under a yes given as `agreed`, or None where it may: `now` is what
    it would be a yes to, worked out again."""
    if now.stops:
        return f"nothing was sent. {' '.join(now.stops)}"
    if not agreed:
        return "nothing was sent: nobody has said yes to what the assistant would send"
    if agreed != now.fingerprint:
        what = ("the round, the provider, its address or its terms"
                if isinstance(now, LetterAgreement) else
                "the paper, the provider, its address, the model, its terms, the kinds of things "
                "that may go or what is said of them")  # fmt: skip
        return (f"nothing was sent. What would go is not what was agreed to: {what} changed since. "
                "Ask the person again, with what it is now.")  # fmt: skip
    return None


__all__ = [
    "CAN_BE_LEFT_OUT",
    "CODE",
    "HOLDS",
    "KINDS",
    "LETTER",
    "Agreement",
    "LeftOut",
    "LetterAgreement",
    "agreement",
    "chosen",
    "letter_agreement",
    "no_tools",
    "refusal",
]
