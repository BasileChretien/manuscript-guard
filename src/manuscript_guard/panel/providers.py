"""Where a review can be sent: the built-in providers, and any the author adds by URL.

One client speaks to all of them, because all but one offer the same chat API. A preset is
therefore a few facts and no code: the base URL, the name of the environment variable that
holds the key, which of the two API shapes it speaks, how it spells an output cap, and
whether it takes the reply's JSON schema or only asks for a JSON object.

Every preset was read from the vendor's own documentation on 2026-10-02, and
`tests/test_review_providers.py` holds the table. **No preset names a model.** Model names
change faster than this toolkit is released, so the author supplies them: `openai/<model>`.

A key is read at the moment of a call, from the environment or, in a job a front end gave one
to, from what it was given (`job_keys`), and goes into one request header.
It is never written to a file, a record, a log or a message; the functions here only say
whether a variable is set.
"""

from __future__ import annotations

import ipaddress
import os
import re
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from manuscript_guard import job_keys

OPENAI = "openai"
ANTHROPIC = "anthropic"
APIS = (OPENAI, ANTHROPIC)

LOOPBACK = frozenset({"localhost", "127.0.0.1", "::1"})

NAME = re.compile(r"[a-z][a-z0-9-]*")
#: Environment variables are upper case by convention, and a key is not. Holding `key_env` to
#: the convention is what stops a key pasted there from being accepted as a variable's name,
#: committed with paper.yaml, and printed by the message that says the variable is unset.
KEY_ENV = re.compile(r"[A-Z][A-Z0-9_]*")
#: How a model a server on this machine passes on is named. Ollama serves its cloud models
#: through the same local API as the ones it runs, and sends their requests to its own
#: servers; it names them with a `-cloud` suffix or a `cloud` tag. A person can give one
#: another name, so only Ollama can say that a model of its runs here (`panel.ollama`).
PASSED_ON = ("-cloud", ":cloud")
#: Where Ollama's own servers are.
OLLAMA_SERVERS = "ollama.com"
#: Visible ASCII and nothing else: what an address or a key is made of.
PRINTABLE = re.compile("[!-~]+")
#: A host name as it is connected to: no percent sign, which urllib would decode.
HOSTNAME = re.compile("[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9.])?")


class ConfigError(Exception):
    """`review.models` or `review.providers` cannot be used as written."""


@dataclass(frozen=True)
class Provider:
    name: str
    base_url: str
    #: The variable holding the key, or None for a provider that takes none.
    key_env: str | None
    api: str = OPENAI
    #: Whether the vendor documents `response_format: {"type": "json_object"}`.
    json_mode: bool = False
    #: Whether the vendor documents `response_format: {"type": "json_schema", ...}`, which
    #: sends the reply's schema for the server to hold the reply to (Drug_Japan D43). It is
    #: sent in place of `json_object`; the reply is validated all the same.
    json_schema: bool = False
    #: The request field that caps the output, where the vendor documents one.
    max_tokens_field: str | None = "max_tokens"
    builtin: bool = False

    @property
    def host(self) -> str:
        """What the author is shown before anything is sent: the host, with its port."""
        return urlsplit(self.base_url).netloc

    @property
    def local(self) -> bool:
        """Whether the address is on this machine. A server there may still pass a request
        on, as Ollama's server does for its cloud models: see `passed_on`."""
        return urlsplit(self.base_url).hostname in LOOPBACK


@dataclass(frozen=True)
class Place:
    """Where a model runs that the Ollama on this machine serves, as that Ollama said it: here,
    unless it is passed to a host, or it is not known, for the reason in `unknown`."""

    passed_to: str | None = None
    unknown: str | None = None
    #: Whether Ollama says that the model can use tools, and None where it does not say. It is
    #: nothing of where the model runs, so two places that differ in it alone are one.
    tools: bool | None = field(default=None, compare=False)
    #: The whole address a model is passed on to and its name there, as Ollama says them. Who is
    #: sent something is said by the host alone, and so is whether two places are one.
    remote: tuple[str, str] | None = field(default=None, compare=False)


#: What is known of a model until Ollama has been asked: that it stays is never assumed.
NOT_ASKED = Place(unknown="Ollama was not asked")


@dataclass(frozen=True)
class Model:
    provider: Provider
    name: str
    #: Read only for a model of the built-in Ollama. The same model is the same whatever was said.
    place: Place = field(default=NOT_ASKED, compare=False)

    @property
    def reader(self) -> str:
        """The name a reading by this model is filed under: `provider/model`."""
        return f"{self.provider.name}/{self.name}"


def of_ollama(model: Model) -> bool:
    """Whether the built-in Ollama serves this model: the one that is asked where it runs."""
    return model.provider.builtin and model.provider.name == "ollama"


def passed_to(model: Model) -> str | None:
    """The host that a model served on this machine is known to be sent on to from there.

    The address cannot say: an Ollama cloud model is reached at `localhost:11434` like a
    model Ollama runs, and the statement said "this machine; nothing leaves it" of a
    manuscript about to go to Ollama's servers. The name can, for a model named as Ollama
    names its cloud's, and Ollama can for every model of its (`place`).
    """
    if not model.provider.local:
        return None
    if model.name.lower().endswith(PASSED_ON):
        return OLLAMA_SERVERS
    return model.place.passed_to if of_ollama(model) else None


def passed_on(model: Model) -> bool:
    """Whether a model served on this machine is known to be sent on from there."""
    return passed_to(model) is not None


def untold(model: Model) -> str | None:
    """Why it is not known whether a model of the built-in Ollama is sent on, or None where it
    is. A server the author adds is not asked, and what is said of it says so."""
    return model.place.unknown if of_ollama(model) and not passed_on(model) else None


def is_ollama_s(host: str) -> bool:
    """Whether a host is one of Ollama's own servers. Ollama can be set to pass a model on to
    another (`OLLAMA_REMOTES`), of whose terms nothing is known here."""
    return host == OLLAMA_SERVERS or host.endswith(f".{OLLAMA_SERVERS}")


def whose(host: str) -> str:
    """How a person is told of the host a server here passes a call on to."""
    return "Ollama's servers" if is_ollama_s(host) else host


def in_context_window(model: Model) -> bool:
    """Whether a model's reply has the room its context window leaves after the prompt, as
    Ollama sets the window (`num_ctx`), where no output cap is set: a model the built-in
    Ollama runs on this machine (Drug_Japan D45). A model it passes on is not one, and one
    that may be passed on is not said to be."""
    return of_ollama(model) and not passed_on(model) and not untold(model)


def _preset(name: str, base_url: str, key_env: str | None, **facts) -> Provider:
    return Provider(name=name, base_url=base_url, key_env=key_env, builtin=True, **facts)


_MOONSHOT = {"json_mode": True, "max_tokens_field": "max_completion_tokens"}
#: The reply's JSON schema is sent to the presets whose API takes one (Basile, 2026-12-10,
#: Drug_Japan D43: two local models each wrote `"ask": "edits"` and the reply was refused).
#: The rest keep `json_object` where they have it.
_SCHEMA = {"json_mode": True, "json_schema": True}

PRESETS: dict[str, Provider] = {
    preset.name: preset
    for preset in (
        _preset(
            "openai",
            "https://api.openai.com/v1",
            "OPENAI_API_KEY",
            **_SCHEMA,
            max_tokens_field="max_completion_tokens",
        ),
        _preset("mistral", "https://api.mistral.ai/v1", "MISTRAL_API_KEY", **_SCHEMA),
        # Kimi is Moonshot AI's model family. The platform has two hosts with separate
        # accounts and keys: `.ai` outside mainland China and `.cn` inside it.
        _preset("moonshot", "https://api.moonshot.ai/v1", "MOONSHOT_API_KEY", **_MOONSHOT),
        _preset("kimi", "https://api.moonshot.ai/v1", "MOONSHOT_API_KEY", **_MOONSHOT),
        _preset("moonshot-cn", "https://api.moonshot.cn/v1", "MOONSHOT_API_KEY", **_MOONSHOT),
        _preset("deepseek", "https://api.deepseek.com", "DEEPSEEK_API_KEY", json_mode=True),
        # OpenRouter passes a schema on to the models that take one; the prompt describes
        # the reply to the rest.
        _preset("openrouter", "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY",
                json_schema=True),  # fmt: skip
        # Google documents a JSON schema in `response_format` for this endpoint, and no output
        # cap, and says it ignores what it does not list.
        _preset(
            "gemini",
            "https://generativelanguage.googleapis.com/v1beta/openai",
            "GEMINI_API_KEY",
            json_schema=True,
            max_tokens_field=None,
        ),
        # Ollama on this machine: no key. A model it runs here keeps the manuscript here; its
        # cloud models, served at the same address, are sent on to Ollama's servers, and it
        # says which is which when it is asked (`panel.ollama`). Ollama
        # documents structured outputs from a JSON schema.
        _preset("ollama", "http://localhost:11434/v1", None, **_SCHEMA),
        _preset("anthropic", "https://api.anthropic.com/v1", "ANTHROPIC_API_KEY", api=ANTHROPIC),
    )
}


def _review(paper: Mapping) -> Mapping:
    review = paper.get("review") if isinstance(paper, Mapping) else None
    return review if isinstance(review, Mapping) else {}


def _as_connected(url: str) -> str | None:
    """The host and port urllib will connect to for this address, as it derives them."""
    try:
        return urllib.request.Request(url).host
    except ValueError:
        return None


def plain_host(hostname: str) -> bool:
    """Whether a host is a name, or an address written the one way everybody reads alike.

    A host that ends in a number is an address, and must be four numbers with dots:
    `2130706433`, `0x7f.1` and `127.1` are each read by the resolver as an address the
    text does not show.
    """
    if ":" in hostname:
        try:
            ipaddress.IPv6Address(hostname)
        except ValueError:
            return False
        return True
    if HOSTNAME.fullmatch(hostname) is None:
        return False
    last = hostname.rstrip(".").rsplit(".", 1)[-1].lower()
    if last.isdigit() or last.startswith("0x"):
        try:
            ipaddress.IPv4Address(hostname)
        except ValueError:
            return False
    return True


def _checked_url(name: str, url: object) -> str:
    """A URL a key and a manuscript may be sent to, without its trailing slash."""
    if not isinstance(url, str) or not url.strip():
        raise ConfigError(f"review.providers.{name} needs a base_url")
    if not PRINTABLE.fullmatch(url):
        raise ConfigError(
            f"review.providers.{name}: base_url holds a space, a line break or a character "
            "outside ASCII; write the address as plain characters"
        )
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        # `http://[::1:11434/v1`, with its bracket missing, or a port that is not a number.
        raise ConfigError(
            f"review.providers.{name}: base_url cannot be read as an address ({exc})"
        ) from None
    if not parts.hostname:
        raise ConfigError(f"review.providers.{name}: base_url names no host")
    if parts.username or parts.password:
        raise ConfigError(
            f"review.providers.{name}: base_url carries a user name or password; the key "
            "comes from the environment variable named in key_env"
        )
    # The authority has to be one host and at most a port, and nothing else. What decides
    # whether a call stays on this machine is the host, and `http://[::1].evil.example` and
    # `http://@localhost` each have a host that is not what the address appears to say.
    host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname
    if parts.netloc.lower() != host + (f":{port}" if port is not None else ""):
        raise ConfigError(
            f"review.providers.{name}: base_url must name one host, with a port if it needs "
            "one, and nothing else before the path"
        )
    # And the host has to be written as the host that is connected to. urllib decodes a
    # percent-encoded host before it connects, so `api.openai.com%2e%65%76%69%6c.example`
    # was shown to the author as written and reached `api.openai.com.evil.example`. Listing
    # the shapes that do this missed one twice (a `%` after the address in brackets reads
    # as a zone id), so the rule is held directly: the host shown must be the host urllib
    # derives from the address, and no `%` is taken in it at all.
    if "%" in parts.netloc or _as_connected(url) != parts.netloc or not plain_host(
        parts.hostname
    ):
        raise ConfigError(
            f"review.providers.{name}: the host in base_url must be written as it is "
            "connected to: letters, digits, dots, hyphens and underscores, or an address "
            "(four numbers with dots, or IPv6 in brackets), with nothing encoded"
        )
    if parts.query or parts.fragment or "?" in url or "#" in url:
        raise ConfigError(
            f"review.providers.{name}: base_url carries a query string; give the address "
            "the chat endpoint sits under and nothing more"
        )
    if parts.scheme != "https" and not (parts.scheme == "http" and parts.hostname in LOOPBACK):
        raise ConfigError(
            f"review.providers.{name}: base_url must be https. Plain http is taken only for "
            "this machine (localhost), because a key and an unpublished manuscript would "
            "otherwise cross the network unencrypted"
        )
    return url.rstrip("/")


def _custom(name: str, entry: object) -> Provider:
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise ConfigError(
            "a name under review.providers is lower-case letters, digits and hyphens, "
            "starting with a letter"
        )
    if name in PRESETS:
        raise ConfigError(
            f"review.providers.{name}: {name!r} is built in and cannot be pointed somewhere "
            "else; give your endpoint a name of its own"
        )
    if not isinstance(entry, Mapping):
        raise ConfigError(f"review.providers.{name} needs a base_url")

    key_env = entry.get("key_env")
    if key_env is not None and not (isinstance(key_env, str) and KEY_ENV.fullmatch(key_env)):
        # The value is not repeated: if it is not a variable's name, it may be a key.
        raise ConfigError(
            f"review.providers.{name}: key_env is the NAME of the environment variable that "
            "holds the key (upper-case letters, digits and underscores), never the key"
        )
    taken = sorted(preset.name for preset in PRESETS.values() if preset.key_env == key_env)
    if key_env is not None and taken:
        # The other half of not letting a built-in name be pointed elsewhere: a paper.yaml
        # somebody else wrote could name the reader's OpenAI key under a provider of its own
        # and have it sent to its host.
        raise ConfigError(
            f"review.providers.{name}: {key_env} is the key of the built-in provider "
            f"{taken[0]}, and is sent only there. Give this provider a variable of its own"
        )
    api = entry.get("api", OPENAI)
    if api not in APIS:
        raise ConfigError(f"review.providers.{name}: api is one of {', '.join(APIS)}")
    # The author says whether the endpoint takes the reply's JSON schema; off unless said
    # (Drug_Japan D43). Anthropic's API is asked as it always was.
    schema = entry.get("json_schema", False)
    if not isinstance(schema, bool):
        raise ConfigError(f"review.providers.{name}: json_schema is true or false")
    if schema and api == ANTHROPIC:
        raise ConfigError(
            f"review.providers.{name}: json_schema is for the chat API OpenAI defined; the "
            "anthropic shape is sent no schema"
        )
    return Provider(name, _checked_url(name, entry.get("base_url")), key_env, api=api,
                    json_schema=schema)  # fmt: skip


def known_providers(paper: Mapping) -> dict[str, Provider]:
    """The presets, and whatever the project adds under `review.providers`."""
    extra = _review(paper).get("providers") or {}
    if not isinstance(extra, Mapping):
        raise ConfigError(
            "review.providers holds one entry for each provider that is not built in: its "
            "name, and under it a base_url"
        )
    return {**PRESETS, **{name: _custom(name, entry) for name, entry in extra.items()}}


def named_model(entry: object, known: Mapping[str, Provider], said_in: str = "") -> Model:
    """The model `provider/model` names, among the providers `known`. `said_in` is where it was
    read, for the message that refuses it."""
    where = f"{said_in}: " if said_in else ""
    provider, slash, name = entry.partition("/") if isinstance(entry, str) else ("", "", "")
    if not slash or not provider or not name.strip() or name != name.strip():
        raise ConfigError(f"{where}{entry!r} is not provider/model, for example openai/<model>")
    if provider not in known:
        raise ConfigError(
            f"{where}no provider called {provider!r}. Built in: "
            f"{', '.join(sorted(PRESETS))}. Any other is added under review.providers "
            "with its base_url"
        )
    return Model(known[provider], name)


def configured_models(paper: Mapping) -> tuple[Model, ...]:
    """The models `review.models` lists, in the order written. Empty when it lists none."""
    listed = _review(paper).get("models")
    known = known_providers(paper)
    if listed is None:
        return ()
    if not isinstance(listed, list):
        raise ConfigError("review.models is a list: [provider/model, provider/model]")

    found: list[Model] = []
    for entry in listed:
        model = named_model(entry, known, "review.models")
        if model in found:
            raise ConfigError(
                f"review.models lists {entry} twice; a second reading by the same model is "
                "the same reading paid for again"
            )
        found.append(model)
    return tuple(found)


def _key(variable: str, address: str, environ: Mapping[str, str] | None) -> str:
    """What `variable` holds in `environ`: where none is given, the key this job was given for
    the provider's own address, and without one what the environment has."""
    own = job_keys.held().at(variable, address) if environ is None else None
    return (own or (os.environ if environ is None else environ).get(variable, "")).strip()


def key_is_set(provider: Provider, environ: Mapping[str, str] | None = None) -> bool | None:
    """Whether the provider's key is in the environment. None when it takes no key.

    The answer is all that leaves this function: not the key, its length or any part of it.
    """
    if provider.key_env is None:
        return None
    return bool(_key(provider.key_env, provider.base_url, environ))


def read_key(provider: Provider, environ: Mapping[str, str] | None = None) -> str | None:
    """The key itself, for the one header it goes into. None when unset or not needed.

    A key that holds a space, a line break or a character outside ASCII is refused here, by
    the variable's name. No provider issues one, so it is a variable set wrongly, and it
    must not reach a header: `http.client` refuses such a header with a message that quotes
    it, key and all.
    """
    if provider.key_env is None:
        return None
    key = _key(provider.key_env, provider.base_url, environ)
    if key and not usable_key(key):
        raise ConfigError(
            f"the key in {provider.key_env} holds a space, a line break or a character "
            "outside ASCII, which no key has. Check how the variable was set; nothing was sent"
        )
    return key or None


def usable_key(key: str) -> bool:
    """Whether a key can go into a request header as it is."""
    return PRINTABLE.fullmatch(key) is not None


__all__ = [
    "ANTHROPIC",
    "OLLAMA_SERVERS",
    "OPENAI",
    "PRESETS",
    "ConfigError",
    "Model",
    "Place",
    "Provider",
    "configured_models",
    "in_context_window",
    "is_ollama_s",
    "key_is_set",
    "known_providers",
    "named_model",
    "of_ollama",
    "passed_on",
    "passed_to",
    "plain_host",
    "read_key",
    "untold",
    "usable_key",
    "whose",
]
