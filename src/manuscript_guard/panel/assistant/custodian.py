"""What a data custodian who restricts sending signs before the assistant sends anything.

The rule is the panel's (`panel.custodian`): a model that the built-in Ollama says it runs on
this machine needs nobody's word, and any other provider needs the custodian's. Two things
differ. The assistant's provider is the person's choice in the app, so `review.models` need not
name it. And the assistant can read the analysis code, which the panel never sends, so there are
two signatures for a provider (Basile, 2026-12-28):

- `G11/custodian/send-to/<provider>`, for the paper and its results. It is the panel's own, for
  the same provider at the same address, so that nobody signs again for what they signed.
- `G11/custodian/send-code-to/<provider>`, for the analysis code. Without it the assistant
  works, and never sees the code.
"""

from __future__ import annotations

from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import INFO, Finding
from manuscript_guard.panel.custodian import (
    CODE,
    GATE,
    ROLE,
    leaves,
    passes_to,
    restricts_sending,
    send_signables,
    where_sent,
)
from manuscript_guard.panel.ollama import located
from manuscript_guard.panel.providers import (
    OLLAMA_SERVERS,
    ConfigError,
    Model,
    Provider,
    configured_models,
    known_providers,
)
from manuscript_guard.said import Said, say
from manuscript_guard.sign_offs import Signable, digest_of, settle

PAPER, ANALYSIS_CODE = "send-to", "send-code-to"
_BEFORE = f"{GATE}/custodian/"


def _signable(
    project: Project, provider: Provider, what: str, passed: bool | list[str], host: str
) -> Signable:
    finding = Finding(GATE, CODE, _message(what, host), path=project.root / "paper.yaml")
    digest = digest_of(what, provider.name, provider.base_url, passed)
    return Signable(ROLE, f"{_BEFORE}{what}/{provider.name}", digest, (finding,))


def _message(what: str, host: str) -> Said:
    if what == ANALYSIS_CODE:
        return say("the data custodian restricts what may be sent, and the analysis code would "
                   "go to {host}", host=host)  # fmt: skip
    return say("the data custodian restricts where the manuscript and its results may be sent, "
               "and the assistant would send them to {host}", host=host)  # fmt: skip


def _leaving(project: Project, provider: Provider) -> list[Model]:
    """The models of `review.models` that are this provider's and leave, each with where it
    runs."""
    try:
        listed = [model for model in configured_models(project.paper) if model.provider == provider]
    except ConfigError:
        return []
    return [model for model in located(listed) if leaves(model)]


def _signed_for(provider: Provider, leaving: list[Model]) -> bool | list[str]:
    """Whom a server here passes on to what it is sent, as `sign` offers it for `provider`: the
    models it is known to pass on say it. Where there is none, the app's choice of a model is not
    known here, and what leaves through the built-in Ollama goes to Ollama's own servers."""
    return passes_to(leaving) if leaving else provider.builtin and provider.local


def _hosts(passed: bool | list[str]) -> set[str]:
    """The hosts a signature names beside the provider's own (`passes_to`)."""
    if isinstance(passed, list):
        return set(passed)
    return {OLLAMA_SERVERS} if passed else set()


def assistant_signables(project: Project, finding: str) -> list[Signable]:
    """What the custodian can sign as `finding` that `send_signables` does not offer: a provider
    `review.models` does not send to, or the analysis code for any. None where they restrict
    nothing, or where there is no such provider."""
    what, slash, name = finding.removeprefix(_BEFORE).partition("/")
    if not finding.startswith(_BEFORE) or not slash or what not in (PAPER, ANALYSIS_CODE):
        return []
    if not restricts_sending(project):
        return []
    try:
        provider = known_providers(project.paper).get(name)
    except ConfigError:
        return []
    if provider is None or any(one.id == finding for one in send_signables(project)):
        return []
    # The record keeps these words, so they name whom it is passed on to, and not the address of
    # this computer alone (round 1 of #1314).
    leaving = _leaving(project, provider)
    return [_signable(project, provider, what, _signed_for(provider, leaving),
                      where_sent(provider, leaving))]  # fmt: skip


def _why(project: Project, model: Model, what: str) -> str | None:
    """Why `what` may not go to `model`, with who can say that it may, or None where it may."""
    if not restricts_sending(project) or not leaves(model):
        return None
    signed = _signed_for(model.provider, _leaving(project, model.provider))
    host = where_sent(model.provider, [model])
    if not _hosts(passes_to([model])) <= _hosts(signed):
        # What `sign` offers is worked out from `review.models`, and would not name this host.
        return (f"{_message(what, host)}; list {model.reader} in review.models in paper.yaml, so "
                "that the custodian can sign for where it goes.")  # fmt: skip
    settled = settle(project, _signable(project, model.provider, what, signed, host))
    said = (f"{f.message}; {f.hint}." if f.hint else f"{f.message}."
            for f in settled if f.severity != INFO)  # fmt: skip
    return " ".join(said) or None


def paper_withheld(project: Project, model: Model) -> str | None:
    """Why the paper and its results may not go to `model`, or None where they may."""
    return _why(project, model, PAPER)


def code_withheld(project: Project, model: Model) -> str | None:
    """Why the analysis code may not go to `model`, or None where it may."""
    return _why(project, model, ANALYSIS_CODE)


__all__ = ["assistant_signables", "code_withheld", "paper_withheld"]
