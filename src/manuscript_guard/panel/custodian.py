"""The data custodian decides whether the manuscript may go to a model provider.

Many data-use agreements forbid sending the data, or what is computed from them, anywhere
the custodian has not agreed to. A review panel read by a model sends the manuscript, and
its results with it, to whichever provider `review.models` names. Where `paper.yaml` says
the custodian restricts that (`custodian: {restricts_sending: true}`), `review --run` sends
to a model the built-in Ollama says it runs on this machine, and to any other provider only
where the data custodian `authors.yaml` names has authorised it: a sign-off (`sign_offs.py`) of
that provider, bound to where its calls go. A provider the author adds is authorised whatever
its address, since one at localhost may be a router or a tunnel, and an Ollama model that the
server here passes on to Ollama's own servers leaves the machine too, whatever its name. Nothing
here sends anything: Ollama is asked where its models run (`panel.ollama`).
"""

from __future__ import annotations

from collections.abc import Sequence

from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import INFO, Finding
from manuscript_guard.panel.ollama import located
from manuscript_guard.panel.providers import (
    OLLAMA_SERVERS,
    ConfigError,
    Model,
    Provider,
    configured_models,
    is_ollama_s,
    passed_on,
    passed_to,
    untold,
    whose,
)
from manuscript_guard.said import say
from manuscript_guard.sign_offs import Signable, digest_of, settle

GATE = "G11"
CODE = "provider-not-authorised"
ROLE = "data_custodian"


def restricts_sending(project: Project) -> bool:
    custodian = project.paper.get("custodian") if isinstance(project.paper, dict) else None
    return isinstance(custodian, dict) and custodian.get("restricts_sending") is True


def signable_id(provider: Provider) -> str:
    return f"{GATE}/custodian/send-to/{provider.name}"


def leaves(model: Model) -> bool:
    """Whether a call to this model may take the manuscript off this machine. Only a
    built-in provider here is taken at its address, for a model it has said that it runs here:
    a provider the author adds at localhost may be a router or a tunnel that sends what it
    receives elsewhere (round 1 of #323), so it is authorised like any other."""
    provider = model.provider
    return not (provider.builtin and provider.local) or passed_on(model) or bool(untold(model))


def where_sent(provider: Provider, models: list[Model]) -> str:
    """Where `provider` takes what these models of its are sent, with whom it passes it on to:
    each host that is signed for (`passes_to`), so that nobody signs for one they did not read."""
    if not (provider.builtin and provider.local) and not any(map(passed_on, models)):
        return provider.host
    others = passes_to(models)
    if isinstance(others, list):
        named = dict.fromkeys(map(whose, others))
        return say("{host} and on to {others}", host=provider.host, others=", ".join(named))
    if any(map(passed_on, models)):
        return say("{host} and on to Ollama's servers", host=provider.host)
    return say("{host}, which may pass it on to Ollama's servers", host=provider.host)


def passes_to(models: list[Model]) -> bool | list[str]:
    """Whom a server here passes on to what these models are sent, as it is signed: False for
    nobody, True for Ollama's servers alone, which is also the most that a model of which
    nothing is known may come to, and otherwise each host."""
    hosts = {passed_to(model) or OLLAMA_SERVERS for model in models
             if passed_on(model) or untold(model)}  # fmt: skip
    return bool(hosts) if all(map(is_ollama_s, hosts)) else sorted(hosts)


def send_signables(project: Project, known: Sequence[Model] = ()) -> list[Signable]:
    """One for each provider `review.models` would send the manuscript off this machine
    through, where the custodian restricts sending; none otherwise. What is signed is the
    provider, its address, and whom a server here passes its calls on to. `known` are models
    that Ollama was asked about already; it is asked about any other."""
    if not restricts_sending(project):
        return []
    try:
        listed = configured_models(project.paper)
    except ConfigError:
        return []
    asked = {model: model for model in known}
    leaving: dict[str, list[Model]] = {}
    for model in located([asked.get(model, model) for model in listed]):
        if leaves(model):
            leaving.setdefault(model.provider.name, []).append(model)
    out = []
    for models in leaving.values():
        provider = models[0].provider
        finding = Finding(
            GATE,
            CODE,
            say("the data custodian restricts where the manuscript and its results may be sent, "
                "and review.models sends them to {host}", host=where_sent(provider, models)),
            path=project.root / "paper.yaml",
        )
        digest = digest_of("send-to", provider.name, provider.base_url, passes_to(models))
        out.append(Signable(ROLE, signable_id(provider), digest, (finding,)))
    return out


def unauthorised(project: Project, models: list[Model]) -> list[Finding]:
    """What stops a run calling these models: for each provider they would leave this
    machine through that the custodian has not authorised as it now stands, the finding,
    with a hint that says who authorises it. A provider with no sign-off to give is
    refused too, rather than sent to."""
    if not restricts_sending(project):
        return []
    standing = {signable.id: signable for signable in send_signables(project, models)}
    stopped: list[Finding] = []
    for provider in {m.provider.name: m.provider for m in models if leaves(m)}.values():
        signable = standing.get(signable_id(provider))
        if signable is None:
            stopped.append(Finding(GATE, CODE,
                                   say("the data custodian restricts where the manuscript may be "
                                       "sent, and {host} is not one review.models names",
                                       host=provider.host), path=project.root / "paper.yaml",
                                   hint="list the model in review.models, so that the "
                                   "custodian can authorise its provider"))  # fmt: skip
            continue
        stopped += [f for f in settle(project, signable) if f.severity != INFO]
    return stopped


__all__ = [
    "CODE",
    "ROLE",
    "leaves",
    "passes_to",
    "restricts_sending",
    "send_signables",
    "signable_id",
    "unauthorised",
    "where_sent",
]
