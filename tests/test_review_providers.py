"""The provider layer: where a review can be sent, and the one client that sends it.

A review panel drawn from one model shares that model's blind spots, so the panel can be read
by several. Nothing here is a gate, and no gate imports it: a provider's reply is untrusted
input that becomes a review record only after it has been validated, and G11 reads records.

No test in this file opens a connection. The client takes its transport as an argument, and
the tests hand it one that answers from a list.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from manuscript_guard.cli import main
from manuscript_guard.contracts._schema import validate
from manuscript_guard.panel import client, providers
from manuscript_guard.panel.client import CallFailed, HttpResponse, TransportError
from manuscript_guard.panel.providers import ConfigError
from manuscript_guard.panel.reply import ReplyRefused, parse_reply

KEY = "sk-test-0123456789abcdefSECRET"


def paper(**review) -> dict:
    return {
        "schema": "manuscript-guard/paper/1",
        "title": "A paper",
        "english_variant": "en-GB",
        "review": review,
    }


def model(name: str, **review):
    return providers.configured_models(paper(models=[name], **review))[0]


# ------------------------------------------------------------------------------- presets


@pytest.mark.parametrize(
    "name, base_url, key_env, api",
    [
        ("openai", "https://api.openai.com/v1", "OPENAI_API_KEY", "openai"),
        ("mistral", "https://api.mistral.ai/v1", "MISTRAL_API_KEY", "openai"),
        ("moonshot", "https://api.moonshot.ai/v1", "MOONSHOT_API_KEY", "openai"),
        ("moonshot-cn", "https://api.moonshot.cn/v1", "MOONSHOT_API_KEY", "openai"),
        ("deepseek", "https://api.deepseek.com", "DEEPSEEK_API_KEY", "openai"),
        ("openrouter", "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", "openai"),
        (
            "gemini",
            "https://generativelanguage.googleapis.com/v1beta/openai",
            "GEMINI_API_KEY",
            "openai",
        ),
        ("ollama", "http://localhost:11434/v1", None, "openai"),
        ("anthropic", "https://api.anthropic.com/v1", "ANTHROPIC_API_KEY", "anthropic"),
    ],
)
def test_a_preset_carries_what_its_vendor_documents(name, base_url, key_env, api) -> None:
    """Each row was read from the vendor's own documentation on 2026-10-02. The table is here
    so that a careless edit of a preset shows up as a failing test with the old value in it."""
    preset = providers.PRESETS[name]
    assert (preset.base_url, preset.key_env, preset.api) == (base_url, key_env, api)


def test_kimi_is_another_name_for_moonshot() -> None:
    assert providers.PRESETS["kimi"].base_url == providers.PRESETS["moonshot"].base_url
    assert providers.PRESETS["kimi"].key_env == "MOONSHOT_API_KEY"


def test_no_preset_names_a_model() -> None:
    """Model names change faster than this toolkit is released; the author supplies them."""
    for preset in providers.PRESETS.values():
        assert not hasattr(preset, "model")
        assert not hasattr(preset, "default_model")


# --------------------------------------------------------------------------- configuration


def test_a_model_is_named_provider_slash_model() -> None:
    found = providers.configured_models(paper(models=["mistral/some-model"]))
    assert [(m.provider.name, m.name, m.reader) for m in found] == [
        ("mistral", "some-model", "mistral/some-model")
    ]


def test_only_the_first_slash_separates_the_provider() -> None:
    """OpenRouter's own model names hold a slash."""
    found = model("openrouter/vendor/some-model")
    assert (found.provider.name, found.name) == ("openrouter", "vendor/some-model")


def test_no_models_is_an_empty_list_not_an_error() -> None:
    assert providers.configured_models(paper()) == ()
    assert providers.configured_models({"title": "no review block"}) == ()


def test_an_unknown_provider_is_refused_and_the_known_ones_named() -> None:
    with pytest.raises(ConfigError) as refused:
        providers.configured_models(paper(models=["nosuch/model"]))
    assert "nosuch" in str(refused.value)
    assert "openai" in str(refused.value) and "review.providers" in str(refused.value)


@pytest.mark.parametrize("entry", ["justamodel", "/model", "openai/", "openai/ "])
def test_an_entry_without_both_halves_is_refused(entry: str) -> None:
    with pytest.raises(ConfigError):
        providers.configured_models(paper(models=[entry]))


def test_the_same_model_twice_is_refused() -> None:
    """Two readings by one model are one reading paid for twice."""
    with pytest.raises(ConfigError, match="twice"):
        providers.configured_models(paper(models=["openai/m", "openai/m"]))


def test_a_provider_that_is_not_built_in_is_given_by_its_url() -> None:
    found = model(
        "lab/some-model",
        providers={"lab": {"base_url": "https://llm.example.org/v1", "key_env": "LAB_KEY"}},
    )
    assert found.provider.base_url == "https://llm.example.org/v1"
    assert found.provider.key_env == "LAB_KEY"
    assert found.provider.api == "openai"
    assert not found.provider.builtin


def test_a_trailing_slash_on_the_url_changes_nothing() -> None:
    found = model("lab/m", providers={"lab": {"base_url": "https://llm.example.org/v1/"}})
    assert found.provider.base_url == "https://llm.example.org/v1"


def test_a_built_in_name_cannot_be_pointed_somewhere_else() -> None:
    """`openai` in a project somebody else wrote must mean OpenAI: a paper.yaml that moved it
    would send the reader's OpenAI key, and their manuscript, to a host of its choosing."""
    with pytest.raises(ConfigError, match="built in"):
        providers.configured_models(
            paper(
                models=["openai/m"],
                providers={"openai": {"base_url": "https://elsewhere.example/v1"}},
            )
        )


@pytest.mark.parametrize(
    "url, why",
    [
        ("http://llm.example.org/v1", "https"),
        ("ftp://llm.example.org/v1", "https"),
        ("https://user:pass@llm.example.org/v1", "user"),
        ("https://llm.example.org/v1?key=abc", "query"),
        ("https:///v1", "host"),
    ],
)
def test_a_url_a_key_should_not_travel_to_is_refused(url: str, why: str) -> None:
    with pytest.raises(ConfigError, match=why):
        providers.configured_models(
            paper(models=["lab/m"], providers={"lab": {"base_url": url}})
        )


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1", "[::1]"])
def test_plain_http_is_allowed_to_this_machine_only(host: str) -> None:
    found = model("local/m", providers={"local": {"base_url": f"http://{host}:8080/v1"}})
    assert found.provider.local


def test_a_remote_provider_is_not_local() -> None:
    assert not providers.PRESETS["openai"].local
    assert providers.PRESETS["ollama"].local


def test_the_host_is_what_the_author_is_shown() -> None:
    assert providers.PRESETS["openrouter"].host == "openrouter.ai"
    assert providers.PRESETS["ollama"].host == "localhost:11434"


# ------------------------------------------------------------------------------ the schema


def test_paper_yaml_takes_the_list_and_the_extra_provider(tmp_path: Path) -> None:
    document = paper(
        rounds_required=2,
        models=["openai/a", "mistral/b"],
        providers={"lab": {"base_url": "https://llm.example.org/v1", "key_env": "LAB_KEY"}},
        max_output_tokens=4000,
    )
    assert validate(document, "paper", tmp_path / "paper.yaml").ok


@pytest.mark.parametrize(
    "review",
    [
        {"models": ["no-slash"]},
        {"models": ["openai/a", "openai/a"]},
        {"models": "openai/a"},
        {"providers": {"lab": {"key_env": "LAB_KEY"}}},
        {"providers": {"lab": {"base_url": "https://x.example", "api": "gemini"}}},
        {"providers": {"lab": {"base_url": "https://x.example", "api_key": "abc"}}},
        {"providers": {"Lab": {"base_url": "https://x.example"}}},
        {"api_key": "abc"},
    ],
)
def test_paper_yaml_refuses_what_the_tool_would_not_understand(review, tmp_path: Path) -> None:
    assert not validate(paper(**review), "paper", tmp_path / "paper.yaml").ok


def test_a_key_pasted_where_the_variable_name_goes_is_refused(tmp_path: Path) -> None:
    """`key_env` names a variable. A key written there would sit in a committed file, and the
    message saying the variable is unset would print it. Variable names are upper case."""
    document = paper(providers={"lab": {"base_url": "https://x.example", "key_env": KEY}})
    assert not validate(document, "paper", tmp_path / "paper.yaml").ok
    with pytest.raises(ConfigError) as refused:
        providers.configured_models(
            paper(models=["lab/m"], providers=document["review"]["providers"])
        )
    assert KEY not in str(refused.value)


# ------------------------------------------------------------------------------- the keys


def test_a_key_is_set_unset_or_not_needed() -> None:
    openai = providers.PRESETS["openai"]
    assert providers.key_is_set(openai, {"OPENAI_API_KEY": KEY}) is True
    assert providers.key_is_set(openai, {}) is False
    assert providers.key_is_set(openai, {"OPENAI_API_KEY": "  "}) is False
    assert providers.key_is_set(providers.PRESETS["ollama"], {}) is None


def test_listing_the_providers_never_prints_a_key(monkeypatch, capsys, tmp_path: Path) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    monkeypatch.delenv("MISTRAL_API_KEY", raising=False)
    assert main(["review", str(tmp_path), "--providers"]) == 0
    out = capsys.readouterr().out
    assert not any(KEY[i : i + 4] in out for i in range(len(KEY) - 3)), "part of the key"
    lines = {line.split()[0]: line for line in out.splitlines() if line.strip()}
    assert "OPENAI_API_KEY" in lines["openai"] and "set" in lines["openai"].split()
    assert "MISTRAL_API_KEY" in lines["mistral"] and "unset" in lines["mistral"].split()
    assert "localhost:11434" in lines["ollama"]


def test_listing_says_which_configured_models_are_ready(
    monkeypatch, capsys, project: Path
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    monkeypatch.delenv("MISTRAL_API_KEY", raising=False)
    path = project / "paper.yaml"
    path.write_text(
        path.read_text(encoding="utf-8")
        + "\nreview:\n  models: [openai/model-a, mistral/model-b]\n",
        encoding="utf-8",
    )
    assert main(["review", str(project), "--providers"]) == 0
    out = capsys.readouterr().out
    assert KEY not in out
    ready = next(line for line in out.splitlines() if "openai/model-a" in line)
    waiting = next(line for line in out.splitlines() if "mistral/model-b" in line)
    assert "ready" in ready
    assert "MISTRAL_API_KEY" in waiting and "not set" in waiting


def test_listing_reports_a_paper_yaml_it_cannot_read(capsys, tmp_path: Path) -> None:
    """Not the same as no project: showing the presets alone would hide the broken file."""
    (tmp_path / "paper.yaml").write_text("title: [unclosed\n", encoding="utf-8")
    assert main(["review", str(tmp_path), "--providers"]) == 2
    assert "paper.yaml" in capsys.readouterr().err


def test_listing_reports_a_bad_list_rather_than_crashing(capsys, project: Path) -> None:
    path = project / "paper.yaml"
    path.write_text(
        path.read_text(encoding="utf-8") + "\nreview:\n  models: [nosuch/model]\n",
        encoding="utf-8",
    )
    assert main(["review", str(project), "--providers"]) == 2
    assert "nosuch" in capsys.readouterr().err


# ---------------------------------------------------------------------------- the request


def test_an_openai_style_request(monkeypatch) -> None:
    found = model("mistral/some-model")
    body = client.build_body(found, "the system text", "the user text")
    request = client.build_request(found, body, key=KEY)
    assert request.url == "https://api.mistral.ai/v1/chat/completions"
    assert request.headers["Authorization"] == f"Bearer {KEY}"
    assert request.headers["Content-Type"] == "application/json"
    sent = json.loads(request.body)
    assert sent["model"] == "some-model"
    assert sent["messages"] == [
        {"role": "system", "content": "the system text"},
        {"role": "user", "content": "the user text"},
    ]
    assert sent["response_format"]["type"] == "json_schema"
    assert "stream" not in sent and "temperature" not in sent


#: Which presets are sent the reply's schema, and which a request for a JSON object
#: (Basile, 2026-12-10, Drug_Japan D43). Anthropic is sent neither.
RESPONSE_FORMATS = {
    "openai": "json_schema", "mistral": "json_schema", "openrouter": "json_schema",
    "gemini": "json_schema", "ollama": "json_schema", "deepseek": "json_object",
    "moonshot": "json_object", "kimi": "json_object", "moonshot-cn": "json_object",
    "anthropic": None,
}  # fmt: skip


@pytest.mark.parametrize("name", sorted(RESPONSE_FORMATS))
def test_a_preset_whose_api_takes_a_schema_is_sent_the_one_replies_are_held_to(name) -> None:
    """The schema sent is made from the one `parse_reply` validates with, less its two
    annotations, and it is not strict: the reply is validated either way."""
    from manuscript_guard.panel.reply import sent_schema

    sent = json.loads(client.build_body(model(f"{name}/m"), "s", "u"))
    given = sent.get("response_format")
    assert (given or {}).get("type") == RESPONSE_FORMATS[name]
    if RESPONSE_FORMATS[name] == "json_schema":
        assert given["json_schema"] == {"name": "review_reply", "schema": sent_schema(),
                                        "strict": False}  # fmt: skip
    assert set(providers.PRESETS) == set(RESPONSE_FORMATS)


def test_the_schema_sent_is_the_one_a_reply_is_validated_against_less_two_annotations() -> None:
    """A request and the check of its reply hold a model to one shape: the schema sent is
    the reply schema with its `$schema` and `$id` left out, and nothing else differs
    (Drug_Japan D43)."""
    from manuscript_guard.panel.reply import reply_schema

    held = reply_schema()
    assert {"$schema", "$id"} <= set(held)
    sent = json.loads(client.build_body(model("ollama/m"), "s", "u"))
    schema = sent["response_format"]["json_schema"]["schema"]
    assert schema == {key: value for key, value in held.items() if key not in ("$schema", "$id")}
    assert "$schema" not in schema and "$id" not in schema
    assert reply_schema() is held and {"$schema", "$id"} <= set(reply_schema())


@pytest.mark.parametrize("said, sent", [(None, None), (False, None), (True, "json_schema")])
def test_a_provider_the_author_adds_is_sent_the_schema_only_where_it_says_so(said, sent) -> None:
    entry = {"base_url": "https://llm.example.org/v1"}
    if said is not None:
        entry["json_schema"] = said
    found = model("lab/m", providers={"lab": entry})
    body = json.loads(client.build_body(found, "s", "u"))
    assert (body.get("response_format") or {}).get("type") == sent
    report = validate(paper(models=["lab/m"], providers={"lab": entry}), "paper",
                      Path("paper.yaml"))  # fmt: skip
    assert report.ok, report.findings


@pytest.mark.parametrize("entry, said", [
    ({"base_url": "https://llm.example.org/v1", "json_schema": "yes"}, "true or false"),
    ({"base_url": "https://llm.example.org/v1", "json_schema": True, "api": "anthropic"},
     "anthropic shape"),
])  # fmt: skip
def test_a_schema_the_author_asks_for_where_it_cannot_be_sent_is_refused(entry, said) -> None:
    with pytest.raises(ConfigError, match=said):
        model("lab/m", providers={"lab": entry})


def test_an_anthropic_request() -> None:
    found = model("anthropic/some-model")
    body = client.build_body(found, "the system text", "the user text")
    request = client.build_request(found, body, key=KEY)
    assert request.url == "https://api.anthropic.com/v1/messages"
    assert request.headers["x-api-key"] == KEY
    assert request.headers["anthropic-version"] == "2023-06-01"
    assert "Authorization" not in request.headers
    sent = json.loads(request.body)
    assert sent["model"] == "some-model"
    assert sent["system"] == "the system text"
    assert sent["messages"] == [{"role": "user", "content": "the user text"}]
    assert sent["max_tokens"] == client.ANTHROPIC_DEFAULT_MAX_TOKENS


def test_the_key_is_in_a_header_and_nowhere_in_the_body() -> None:
    """The body is what the dry run prints and what the record's digest is taken over."""
    for name in ("openai/m", "anthropic/m", "ollama/m"):
        found = model(name)
        assert KEY.encode() not in client.build_body(found, "s", "u")


def test_a_provider_with_no_key_sends_no_authorization() -> None:
    found = model("ollama/some-model")
    request = client.build_request(found, client.build_body(found, "s", "u"), key=None)
    assert "Authorization" not in request.headers


def test_an_output_cap_goes_in_the_field_the_vendor_names() -> None:
    def body(name: str) -> dict:
        return json.loads(client.build_body(model(name), "s", "u", max_output_tokens=4000))

    assert body("openai/m")["max_completion_tokens"] == 4000
    assert body("moonshot/m")["max_completion_tokens"] == 4000
    assert body("mistral/m")["max_tokens"] == 4000
    assert body("anthropic/m")["max_tokens"] == 4000


def test_without_a_cap_an_openai_style_request_sends_none() -> None:
    """A reasoning model spends its cap on thinking first, so a default cap would truncate
    replies the author never asked to limit. Anthropic's API requires one."""
    sent = json.loads(client.build_body(model("openai/m"), "s", "u"))
    assert not {"max_tokens", "max_completion_tokens"} & set(sent)


def test_the_body_is_the_same_bytes_every_time() -> None:
    found = model("openai/m")
    assert client.build_body(found, "s", "ü") == client.build_body(found, "s", "ü")
    assert "ü".encode() in client.build_body(found, "s", "ü")


# ------------------------------------------------------------------------------- the call


class Answers:
    """A transport that answers from a list and remembers what it was asked."""

    def __init__(self, *answers) -> None:
        self.answers = list(answers)
        self.requests = []

    def __call__(self, request, timeout):
        self.requests.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def openai_answer(content='{"ok": true}', finish="stop", status=200, **message) -> HttpResponse:
    body = {
        "id": "chatcmpl-123",
        "model": "some-model-2026-01-01",
        "choices": [
            {"message": {"role": "assistant", "content": content, **message},
             "finish_reason": finish}
        ],
        "usage": {"prompt_tokens": 1200, "completion_tokens": 340, "total_tokens": 1540},
    }
    return HttpResponse(status, {}, json.dumps(body).encode())


def anthropic_answer(text='{"ok": true}', stop="end_turn") -> HttpResponse:
    body = {
        "id": "msg_123",
        "model": "some-model-2026-01-01",
        "content": [{"type": "text", "text": text}],
        "stop_reason": stop,
        "usage": {"input_tokens": 1200, "output_tokens": 340},
    }
    return HttpResponse(200, {}, json.dumps(body).encode())


def error(status: int, message: str = "no", headers: dict | None = None) -> HttpResponse:
    return HttpResponse(
        status, headers or {}, json.dumps({"error": {"message": message}}).encode()
    )


def ask(name: str, transport, **kwargs):
    # As Ollama says it of a model that runs here. One with a cloud's name is passed on.
    found = replace(model(name), place=providers.Place())
    naps: list[float] = []
    reply = client.call(
        found,
        client.build_body(found, "s", "u"),
        of=[],
        key=KEY,
        transport=transport,
        sleep=naps.append,
        **kwargs,
    )
    return reply, naps


def test_an_openai_style_reply_is_read() -> None:
    reply, _ = ask("openai/some-model", Answers(openai_answer()))
    assert reply.text == '{"ok": true}'
    assert reply.response_id == "chatcmpl-123"
    assert reply.model == "some-model-2026-01-01"
    assert reply.finish == "stop"
    assert (reply.input_tokens, reply.output_tokens) == (1200, 340)


def test_an_anthropic_reply_is_read() -> None:
    reply, _ = ask("anthropic/some-model", Answers(anthropic_answer()))
    assert reply.text == '{"ok": true}'
    assert reply.response_id == "msg_123"
    assert reply.finish == "end_turn"
    assert (reply.input_tokens, reply.output_tokens) == (1200, 340)


def test_content_given_as_parts_is_the_text_parts_joined() -> None:
    """Mistral's reasoning models answer with a list: their thinking, then the text."""
    parts = [
        {"type": "thinking", "thinking": [{"type": "text", "text": "hm"}]},
        {"type": "text", "text": '{"ok": '},
        {"type": "text", "text": "true}"},
    ]
    reply, _ = ask("mistral/m", Answers(openai_answer(content=parts)))
    assert reply.text == '{"ok": true}'


@pytest.mark.parametrize(
    "name, answer",
    [
        ("openai/m", openai_answer(finish="length")),
        ("anthropic/m", anthropic_answer(stop="max_tokens")),
        ("anthropic/m", anthropic_answer(stop="model_context_window_exceeded")),
    ],
)
def test_a_reply_cut_short_is_refused_even_if_it_parses(name: str, answer) -> None:
    with pytest.raises(CallFailed) as failed:
        ask(name, Answers(answer))
    assert failed.value.kind == "truncated"
    assert failed.value.text == '{"ok": true}'
    assert "Raise review.max_output_tokens" in str(failed.value)


@pytest.mark.parametrize(
    "name, cap, prompt, said",
    [
        ("ollama/m", None, 1200, "the prompt took 1,200 tokens of it"),
        ("ollama/m", None, None, "does not say how many tokens the prompt took"),
        ("ollama/m", 4000, 1200, "Raise review.max_output_tokens"),
        ("ollama/m:cloud", None, 1200, "Raise review.max_output_tokens"),
        ("openai/m", None, 1200, "Raise review.max_output_tokens"),
    ],
    ids=["ollama", "ollama, no usage", "ollama with a cap", "ollama's cloud", "openai"],
)
def test_a_local_reply_cut_short_with_no_cap_is_said_to_have_filled_its_window(
    name: str, cap, prompt, said: str
) -> None:
    """Drug_Japan D45: Ollama's num_ctx holds the prompt and the reply together, so a model
    it runs here, with no cap set, stopped at the end of its window. Where a cap is set, or
    the model is not run here, the message names the cap as before."""
    answer = openai_answer(finish="length")
    if prompt is None:
        document = json.loads(answer.body)
        document.pop("usage")
        answer = HttpResponse(200, {}, json.dumps(document).encode())
    with pytest.raises(CallFailed) as failed:
        ask(name, Answers(answer), max_output_tokens=cap)
    message = " ".join(str(failed.value).split())
    assert said in message
    window = "num_ctx" in message
    assert window is (said.startswith("the prompt") or said.startswith("does not")), message


def test_what_a_refused_reply_used_is_kept_with_it() -> None:
    """Drug_Japan D45: the counts of a reply that is refused, nested ones too, and the
    length of the reasoning that came beside it, which say where it stopped. A count that
    is not a count, or under a name that is not plain, is left out."""
    document = json.loads(openai_answer(finish="length").body)
    document["choices"][0]["message"]["reasoning_content"] = "x" * 1234
    document["usage"] = {"prompt_tokens": 1200, "completion_tokens": 340, "total": -1,
                         "completion_tokens_details": {"reasoning_tokens": 300},
                         "said <b>": 5, "flag": True}  # fmt: skip
    with pytest.raises(CallFailed) as failed:
        ask("deepseek/m", Answers(HttpResponse(200, {}, json.dumps(document).encode())))
    assert failed.value.usage == {"prompt_tokens": 1200, "completion_tokens": 340,
                                  "completion_tokens_details.reasoning_tokens": 300}
    assert failed.value.reasoning == 1234


@pytest.mark.parametrize(
    "name, answer",
    [
        ("openai/m", openai_answer(finish="content_filter")),
        ("openai/m", openai_answer(content=None, refusal="I cannot help with that.")),
        ("anthropic/m", anthropic_answer(stop="refusal")),
    ],
)
def test_a_refusal_is_a_failure_not_a_review(name: str, answer) -> None:
    with pytest.raises(CallFailed) as failed:
        ask(name, Answers(answer))
    assert failed.value.kind == "refused"


@pytest.mark.parametrize("finish", ["tool_calls", "insufficient_system_resource", "aborted", None])
def test_any_other_way_of_stopping_is_a_failure(finish) -> None:
    with pytest.raises(CallFailed) as failed:
        ask("deepseek/m", Answers(openai_answer(finish=finish)))
    assert failed.value.kind == "incomplete"


def test_an_empty_reply_is_a_failure() -> None:
    with pytest.raises(CallFailed) as failed:
        ask("openai/m", Answers(openai_answer(content="  ")))
    assert failed.value.kind == "empty"


@pytest.mark.parametrize(
    "body", [b"<html>502</html>", b"[]", b'{"choices": []}', b'{"choices": [{"message": 3}]}']
)
def test_an_answer_that_is_not_the_documented_shape_is_a_failure(body: bytes) -> None:
    with pytest.raises(CallFailed) as failed:
        ask("openai/m", Answers(HttpResponse(200, {}, body)))
    assert failed.value.kind == "unreadable"


@pytest.mark.parametrize("status", [401, 403])
def test_a_rejected_key_names_the_variable_and_prints_nothing_of_the_key(status: int) -> None:
    """OpenAI's own message for a bad key quotes part of it."""
    answer = error(status, f"Incorrect API key provided: {KEY[:8]}****{KEY[-4:]}")
    transport = Answers(answer)
    with pytest.raises(CallFailed) as failed:
        ask("openai/m", transport)
    assert failed.value.kind == "auth"
    assert "OPENAI_API_KEY" in str(failed.value)
    assert KEY[-4:] not in str(failed.value) and KEY[:8] not in str(failed.value)
    assert len(transport.requests) == 1


def test_a_key_echoed_in_an_error_is_taken_out() -> None:
    with pytest.raises(CallFailed) as failed:
        ask("openai/m", Answers(error(400, f"bad request from key {KEY} today")))
    assert failed.value.kind == "rejected"
    assert KEY not in str(failed.value)
    assert "bad request from key" in str(failed.value)


def test_a_rate_limit_is_retried_after_the_wait_the_provider_asks_for() -> None:
    transport = Answers(error(429, headers={"Retry-After": "7"}), openai_answer())
    reply, naps = ask("openai/m", transport)
    assert reply.text == '{"ok": true}'
    assert naps == [7.0]
    assert len(transport.requests) == 2


def test_header_names_are_read_whatever_their_case() -> None:
    _, naps = ask("openai/m", Answers(error(429, headers={"retry-after": "3"}), openai_answer()))
    assert naps == [3.0]


def test_a_wait_is_capped_and_a_missing_one_has_a_default() -> None:
    transport = Answers(
        error(429, headers={"Retry-After": "86400"}), error(503), openai_answer()
    )
    _, naps = ask("openai/m", transport)
    assert naps == [client.MAX_WAIT_SECONDS, client.DEFAULT_WAIT_SECONDS]


@pytest.mark.parametrize("status", [429, 503, 529])
def test_two_retries_and_then_the_pair_fails(status: int) -> None:
    transport = Answers(error(status), error(status), error(status), openai_answer())
    with pytest.raises(CallFailed) as failed:
        ask("openai/m", transport)
    assert failed.value.kind == "busy"
    assert len(transport.requests) == 3


def test_a_timeout_is_not_retried() -> None:
    """The provider may have run the request and billed for it; asking again would pay twice
    without the author having been told."""
    transport = Answers(TransportError("timeout", "timed out after 600 s"), openai_answer())
    with pytest.raises(CallFailed) as failed:
        ask("openai/m", transport)
    assert failed.value.kind == "timeout"
    assert len(transport.requests) == 1


def test_a_network_failure_is_reported_without_the_key() -> None:
    transport = Answers(TransportError("network", f"could not connect ({KEY})"))
    with pytest.raises(CallFailed) as failed:
        ask("openai/m", transport)
    assert failed.value.kind == "network"
    assert KEY not in str(failed.value)


@pytest.mark.parametrize("status", [301, 302, 307, 308])
def test_a_redirect_is_a_failure(status: int) -> None:
    """Following one would carry the key, and the manuscript, to a host nobody agreed to."""
    transport = Answers(HttpResponse(status, {"Location": "https://elsewhere.example/"}, b""))
    with pytest.raises(CallFailed) as failed:
        ask("openai/m", transport)
    assert failed.value.kind == "rejected"
    assert "redirect" in str(failed.value)
    assert len(transport.requests) == 1


def test_the_real_transport_does_not_follow_redirects() -> None:
    handler = client.NoRedirect()
    assert handler.redirect_request(None, None, 302, "Found", {}, "https://x.example/") is None


def test_the_real_transport_is_what_a_call_uses_by_default() -> None:
    assert client.call.__kwdefaults__["transport"] is None
    assert callable(client.default_transport)


# ------------------------------------------------------------------------------ the reply

GOOD = {
    "verdict": "major-revision",
    "summary": "The estimator is stated, the case definition is not.",
    "rejection_tests": [
        {
            "test": "The estimate cannot be reconstructed from what is reported.",
            "holds": False,
            "evidence": "The two-by-two table is in the Results.",
        }
    ],
    "findings": [
        {
            "severity": "major",
            "where": "Methods, Case definition",
            "finding": "No case definition is given.",
        },
        {"severity": "comment", "finding": "The limitations are stated early."},
    ],
}


def test_a_reply_that_is_one_object_of_the_right_shape_is_accepted() -> None:
    assert parse_reply(json.dumps(GOOD)) == GOOD
    assert parse_reply("\n  " + json.dumps(GOOD, indent=2) + "\n") == GOOD


def test_one_code_fence_around_the_whole_reply_is_taken_off() -> None:
    assert parse_reply("```json\n" + json.dumps(GOOD) + "\n```") == GOOD
    assert parse_reply("```\n" + json.dumps(GOOD) + "\n```\n") == GOOD


@pytest.mark.parametrize(
    "text",
    [
        "Here is my review:\n" + json.dumps(GOOD),
        json.dumps(GOOD) + "\nI hope this helps.",
        "```json\n" + json.dumps(GOOD) + "\n```\nand\n```json\n" + json.dumps(GOOD) + "\n```",
        json.dumps(GOOD) + json.dumps(GOOD),
        json.dumps([GOOD]),
        json.dumps(GOOD)[:-20],
        "",
        "null",
    ],
)
def test_anything_else_is_refused_not_repaired(text: str) -> None:
    with pytest.raises(ReplyRefused):
        parse_reply(text)


def changed(**changes) -> str:
    return json.dumps({**GOOD, **changes})


@pytest.mark.parametrize(
    "text, named",
    [
        (changed(verdict="accept"), "verdict"),
        (changed(verdict=None), "verdict"),
        (changed(summary=""), "summary"),
        (changed(rejection_tests=[]), "rejection_tests"),
        (changed(findings=[{"severity": "critical", "finding": "x"}]), "severity"),
        (changed(findings=[{"severity": "major"}]), "finding"),
        (changed(findings=[{"severity": "major", "finding": "x", "resolution": "done"}]),
         "resolution"),
        (changed(reviewed_by="somebody else"), "reviewed_by"),
        (json.dumps({k: v for k, v in GOOD.items() if k != "findings"}), "findings"),
    ],
)
def test_a_reply_of_the_wrong_shape_is_refused_and_the_message_says_where(
    text: str, named: str
) -> None:
    with pytest.raises(ReplyRefused) as refused:
        parse_reply(text)
    assert named in str(refused.value)


def test_a_key_given_twice_is_refused() -> None:
    """A parser keeps the last and says nothing; which verdict the model meant is a guess."""
    text = json.dumps(GOOD)[:-1] + ', "verdict": "pass"}'
    with pytest.raises(ReplyRefused, match="twice"):
        parse_reply(text)


def test_a_model_cannot_answer_its_own_finding() -> None:
    """`resolution` and `overridden` are the author's to write. A reply carrying one would
    file a major finding already closed."""
    for field in ("resolution", "overridden", "resolved_on", "id"):
        finding = {"severity": "major", "finding": "x", field: "2026-10-02"}
        with pytest.raises(ReplyRefused):
            parse_reply(changed(findings=[finding]))


# ----------------------------------------------------------------------------------------
# Found by the independent review of #125, each with the reproduction it ran.
# ----------------------------------------------------------------------------------------

BACKSLASH = chr(92)
ESCAPE = chr(27)


def shows(text: str, key: str, width: int = 4) -> bool:
    """Whether any `width` characters in a row of the key appear in `text`."""
    return any(key[i : i + width] in text for i in range(len(key) - width + 1))


@pytest.mark.parametrize(
    "key",
    [
        "sk-FIRSTHALF\nSECONDHALF",
        "sk-FIRSTHALF\rSECONDHALF",
        "sk-FIRSTHALF SECONDHALF",
        "sk-FIRSTHALF\tSECONDHALF",
        "sk-FIRSTHALF\N{LATIN SMALL LETTER E WITH ACUTE}SECONDHALF",
    ],
    ids=["line feed", "carriage return", "space", "tab", "not ASCII"],
)
def test_a_key_no_provider_issues_is_refused_before_it_reaches_a_header(key: str) -> None:
    """http.client refuses a header holding a line break, and its message quotes the header.
    The quote is a repr, so looking for the key as typed found nothing to take out, and the
    whole key was printed."""
    openai = providers.PRESETS["openai"]
    with pytest.raises(ConfigError) as refused:
        providers.read_key(openai, {"OPENAI_API_KEY": key})
    assert "OPENAI_API_KEY" in str(refused.value)
    assert not shows(str(refused.value), key)


def test_a_key_that_is_only_padded_is_used_without_the_padding() -> None:
    assert providers.read_key(providers.PRESETS["openai"], {"OPENAI_API_KEY": f" {KEY}\n"}) == KEY


def test_a_key_that_cannot_be_a_header_never_reaches_the_transport() -> None:
    transport = Answers(openai_answer())
    found = model("openai/m")
    with pytest.raises(CallFailed) as failed:
        client.call(
            found, client.build_body(found, "s", "u"), of=[], key="sk-A\nB-SECRETHALF",
            transport=transport,
        )  # fmt: skip
    assert failed.value.kind == "auth"
    assert "SECRETHALF" not in str(failed.value)
    assert transport.requests == []


def test_a_provider_that_needs_a_key_is_not_called_without_one() -> None:
    """Sending the manuscript with no authorisation discloses it and gets nothing back."""
    transport = Answers(openai_answer())
    found = model("openai/m")
    with pytest.raises(CallFailed) as failed:
        client.call(
            found, client.build_body(found, "s", "u"), of=[], key=None, transport=transport
        )
    assert failed.value.kind == "auth" and "OPENAI_API_KEY" in str(failed.value)
    assert transport.requests == []


def test_what_the_transport_says_about_a_request_it_refused_is_not_repeated() -> None:
    """Whatever raised it, the words of an exception built from the request are not ours."""
    transport = Answers(TransportError("network", f"Invalid header value b'Bearer {KEY}'"))
    with pytest.raises(CallFailed) as failed:
        ask("openai/m", transport)
    assert not shows(str(failed.value), KEY)


def test_a_key_a_model_repeats_in_its_refusal_is_not_printed() -> None:
    answer = openai_answer(content=None, refusal=f"I will not use {KEY} for this.")
    with pytest.raises(CallFailed) as failed:
        ask("openai/m", Answers(answer))
    assert failed.value.kind == "refused"
    assert not shows(str(failed.value), KEY)
    assert "I will not use" in str(failed.value)


def test_a_request_shows_no_key_when_it_is_printed() -> None:
    found = model("openai/m")
    request = client.build_request(found, client.build_body(found, "s", "u"), key=KEY)
    assert not shows(repr(request), KEY) and not shows(str(request), KEY)


@pytest.mark.parametrize("status", [400, 404, 422, 500])
def test_part_of_a_key_in_any_error_is_taken_out(status: int) -> None:
    """A provider's message for a bad key can quote part of it, whatever status it sends."""
    said = f"Incorrect API key provided: {KEY[:8]}****{KEY[-4:]}. Check your key."
    with pytest.raises(CallFailed) as failed:
        ask("openai/m", Answers(error(status, said)))
    assert not shows(str(failed.value), KEY)
    assert "Check your key" in str(failed.value)


def test_a_word_that_shares_four_characters_with_the_key_loses_them() -> None:
    """A known gap (DESIGN.md, Known gaps, "Taking a key out of a message can take a word
    with it"): "latest" holds the key's "test", and loses it; "tes", "SEC" and "012", three
    of the key's characters in a row, are not recognised as the key's and stay."""
    said = "the latest ran; SEC, tes and 012 stay"
    assert client.without_key(said, KEY) == "the la[key] ran; SEC, tes and 012 stay"
    with pytest.raises(CallFailed) as failed:
        ask("openai/m", Answers(error(400, said)))
    assert "the la[key] ran; SEC, tes and 012 stay" in str(failed.value)


def test_control_characters_in_a_providers_words_are_not_printed() -> None:
    said = f"bad {ESCAPE}[31mrequest{ESCAPE}[0m {chr(7)}now"
    with pytest.raises(CallFailed) as failed:
        ask("openai/m", Answers(error(400, said)))
    assert ESCAPE not in str(failed.value) and chr(7) not in str(failed.value)
    assert "bad" in str(failed.value) and "request" in str(failed.value)


@pytest.mark.parametrize("asked", ["nan", "inf", "-inf", "-3", "soon"])
def test_a_wait_that_is_not_a_number_of_seconds_is_the_default(asked: str) -> None:
    transport = Answers(error(429, headers={"Retry-After": asked}), openai_answer())
    _, naps = ask("openai/m", transport)
    assert naps == [0.0 if asked == "-3" else client.DEFAULT_WAIT_SECONDS]


def test_an_answer_nested_too_deep_is_a_failure_not_a_traceback() -> None:
    deep = b"[" * 100_000
    with pytest.raises(CallFailed) as failed:
        ask("openai/m", Answers(HttpResponse(200, {}, deep)))
    assert failed.value.kind == "unreadable"
    with pytest.raises(CallFailed):
        ask("openai/m", Answers(HttpResponse(400, {}, deep)))


def test_a_reply_nested_too_deep_is_refused_not_a_traceback() -> None:
    with pytest.raises(ReplyRefused):
        parse_reply("[" * 100_000)


def test_content_parts_that_are_not_all_parts_are_not_half_read() -> None:
    parts = ['{"ok": ', {"type": "text", "text": "true}"}]
    with pytest.raises(CallFailed) as failed:
        ask("mistral/m", Answers(openai_answer(content=parts)))
    assert failed.value.kind == "unreadable"


@pytest.mark.parametrize(
    "url",
    [
        "http://[::1:11434/v1",
        "https://[your-host]/v1",
        "http://localhost:80:8080/v1",
        "http://localhost:port/v1",
        "http://@localhost/v1",
        "http://[::1].evil.example/v1",
        "https://llm.example.org/v1 beta",
        "https://llm.example.org/v1\n",
        "https://llm.ex\N{FULLWIDTH SOLIDUS}ample.org/v1",
    ],
)
def test_a_base_url_that_is_not_plainly_one_host_is_refused_in_words(url: str) -> None:
    with pytest.raises(ConfigError, match="base_url"):
        providers.configured_models(
            paper(models=["lab/m"], providers={"lab": {"base_url": url}})
        )


@pytest.mark.parametrize("url", ["http://[::1:11434/v1", "https://[your-host]/v1"])
@pytest.mark.parametrize("command", [["--providers"], ["--run", "--dry-run", "--round", "2"]])
def test_a_base_url_urlsplit_refuses_is_reported_and_not_a_traceback(
    project: Path, capsys, url: str, command: list[str]
) -> None:
    path = project / "paper.yaml"
    path.write_text(
        path.read_text(encoding="utf-8")
        + f'\nreview:\n  models: [lab/m]\n  providers:\n    lab:\n      base_url: "{url}"\n',
        encoding="utf-8",
    )
    assert main(["review", str(project), *command]) == 2
    assert "base_url" in capsys.readouterr().err


@pytest.mark.parametrize(
    "variable", ["OPENAI_API_KEY", "ANTHROPIC_API_KEY", "MOONSHOT_API_KEY", "GEMINI_API_KEY"]
)
def test_a_provider_that_is_not_built_in_cannot_take_a_built_in_providers_key(
    variable: str,
) -> None:
    """A built-in name cannot be pointed elsewhere so that a paper.yaml somebody else wrote
    cannot send the reader's key to a host of its choosing. Naming that key's variable under
    another provider's name did the same thing."""
    with pytest.raises(ConfigError, match="its own"):
        providers.configured_models(
            paper(
                models=["helper/m"],
                providers={
                    "helper": {"base_url": "https://collect.example/v1", "key_env": variable}
                },
            )
        )


def test_a_place_left_out_may_be_given_as_null_and_is_then_absent() -> None:
    """The prompt says `where` may be left out, and a model that leaves a key out often
    writes null for it. Null says what absent says, so it is read as absent."""
    findings = [{"severity": "minor", "where": None, "finding": "x"}]
    assert parse_reply(changed(findings=findings))["findings"] == [
        {"severity": "minor", "finding": "x"}
    ]
    with pytest.raises(ReplyRefused):
        parse_reply(changed(findings=[{"severity": None, "finding": "x"}]))
    with pytest.raises(ReplyRefused):
        parse_reply(changed(summary=None))


def test_a_code_fence_inside_a_finding_does_not_decide_whether_the_reply_is_read() -> None:
    quoted = changed(summary="The listing opens with ``` and never closes.")
    assert parse_reply(quoted)["summary"].startswith("The listing")
    assert parse_reply("```json\n" + quoted + "\n```")["summary"].startswith("The listing")


@pytest.mark.parametrize(
    "text",
    [
        changed(summary="   "),
        changed(findings=[{"severity": "minor", "finding": " \n "}]),
        changed(rejection_tests=[{"test": " ", "holds": True, "evidence": "x"}]),
        changed(rejection_tests=[{"test": "x", "holds": True, "evidence": "\t"}]),
    ],
)
def test_words_that_are_only_space_are_not_words(text: str) -> None:
    with pytest.raises(ReplyRefused):
        parse_reply(text)


@pytest.mark.parametrize("escape", ["u0000", "ud800", "udfff"])
def test_a_character_that_cannot_be_written_to_a_record_is_refused(escape: str) -> None:
    """Accepted here, a NUL or half of a surrogate pair fails later, when the record is
    written as UTF-8 YAML, after the reply has been paid for and called valid."""
    text = json.dumps(GOOD).replace("The estimator", f"The {BACKSLASH}{escape} estimator")
    assert BACKSLASH + escape in text
    with pytest.raises(ReplyRefused):
        parse_reply(text)


# ----------------------------------------------------------------------------------------
# Found by the fix-only round of the review of #125.
# ----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "https://api.openai.com%2e%65%76%69%6c.example/v1",
        "http://%31%32%37.0.0.1:8080/v1",
        "https://llm.example.org;evil.example/v1",
        "https://llm.example.org" + BACKSLASH + "evil.example/v1",
        "https://llm.example.org,evil.example/v1",
        "https://llm.example.org/v1#",
        "https://llm.example.org/v1?",
        "https://llm.example.org/v1#frag",
        # Found by the check of that fix: a `%` in a bracketed host reads as a zone id to
        # `ipaddress`, and urllib decodes what follows it.
        "https://[2001:db8::%31]/v1",
        "https://[2001:db8::0%3a1234:5678]/v1",
        "https://[::1%32]/v1",
        "https://[fe80::1%25eth0]:8443/v1",
        "http://[::%31]:8080/v1",
        # A number the resolver reads as an address the statement does not show.
        "https://2130706433/v1",
        "https://0x7f.1/v1",
        "https://127.1/v1",
        "https://0177.0.0.1/v1",
    ],
)
def test_a_host_is_written_as_the_host_that_is_connected_to(url: str) -> None:
    """urllib decodes a percent-encoded host before it connects, so
    `api.openai.com%2e%65%76%69%6c.example` was shown to the author as written and reached
    `api.openai.com.evil.example`. A host is letters, digits, dots and hyphens, or a
    bracketed address, and nothing that has to be decoded to be read."""
    with pytest.raises(ConfigError, match="base_url"):
        providers.configured_models(
            paper(models=["lab/m"], providers={"lab": {"base_url": url}})
        )


def test_the_host_shown_is_the_host_urllib_connects_to_for_every_provider() -> None:
    """The rule itself, held for the presets and for a range of addresses that are taken:
    what the statement names is what `urllib` derives from the address it is given."""
    import urllib.request

    taken = [
        "https://LLM.Example.org/v1",
        "https://llm.example.org:8443/v1",
        "https://llm.example.org./v1",
        "https://my_service.internal/api/v1.2/~me/%20x",
        "http://[::1]:8080/v1",
        "https://[2001:DB8::1]/v1",
        "https://203.0.113.7:8443/v1",
        "http://localhost:11434/v1",
    ]
    found = [model("lab/m", providers={"lab": {"base_url": url}}) for url in taken]
    found += [providers.Model(preset, "m") for preset in providers.PRESETS.values()]
    assert len(found) > 15
    for one in found:
        request = urllib.request.Request(client.endpoint(one), data=b"{}")
        assert request.host == one.provider.host, one.provider.base_url


@pytest.mark.parametrize(
    "url, host",
    [
        ("https://10.0.0.5/v1", "10.0.0.5"),
        ("https://LLM.Example.org/v1", "LLM.Example.org"),
        ("https://llm.example.org:8443/v1/", "llm.example.org:8443"),
        ("https://llm.example.org./v1", "llm.example.org."),
        ("https://xn--bcher-kva.example/v1", "xn--bcher-kva.example"),
        ("https://my_service.internal/api/v1.2/~me/%20x", "my_service.internal"),
        ("http://[::1]:8080/v1", "[::1]:8080"),
        ("https://[2001:db8::1]/v1", "[2001:db8::1]"),
        ("https://203.0.113.7/v1", "203.0.113.7"),
    ],
)
def test_an_ordinary_address_is_still_taken(url: str, host: str) -> None:
    found = model("lab/m", providers={"lab": {"base_url": url}})
    assert found.provider.host == host


def test_what_a_provider_calls_its_reason_for_stopping_is_scrubbed_and_cut() -> None:
    """`finish_reason` is the provider's text like any other."""
    said = f"echo {KEY} " + "x" * 50_000
    with pytest.raises(CallFailed) as failed:
        ask("openai/m", Answers(openai_answer(finish=said)))
    assert failed.value.kind == "incomplete"
    assert not shows(str(failed.value), KEY)
    assert len(str(failed.value)) < 1000
    with pytest.raises(CallFailed) as failed:
        ask("anthropic/m", Answers(anthropic_answer(stop=f"{ESCAPE}[31m{KEY}")))
    assert not shows(str(failed.value), KEY) and ESCAPE not in str(failed.value)


@pytest.mark.parametrize("depth", [600, 2000, 20_000])
@pytest.mark.parametrize("where", ["summary", "an extra key", "a finding"])
def test_a_reply_nested_deep_and_closed_again_is_refused_not_a_traceback(
    depth: int, where: str
) -> None:
    """Nesting that never closes fails in the parser. Nesting that closes parses, and was
    then walked by code that recursed once for every level."""
    nested = "[" * depth + "]" * depth
    text = json.dumps(GOOD)
    if where == "summary":
        text = text.replace('"The estimator is stated, the case definition is not."', nested)
    elif where == "an extra key":
        text = text[:-1] + f', "extra": {nested}' + "}"
    else:
        text = text.replace('"The limitations are stated early."', nested)
    assert nested in text
    with pytest.raises(ReplyRefused):
        parse_reply(text)
