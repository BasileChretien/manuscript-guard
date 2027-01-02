"""What a person says yes to before the app's assistant sends anything (E13).

The yes is to one provider at its address, one model, its terms and the kinds of things that may
go, held by a fingerprint: once one of these is another, the yes is to something else and nothing
is sent. A data custodian who restricts sending decides first, for the paper, and by a signature of
its own for the analysis code (Basile, 2026-12-28). The journal's letter has its own yes.

Nothing here opens a connection: Ollama is a stand-in, asked as the panel asks it.
"""

from __future__ import annotations

import copy
import json
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from conftest import ollama_runs_them_here  # noqa: E402
from test_review_data import held  # noqa: E402
from test_review_ollama import restrict  # noqa: E402
from test_review_run import KEY_A  # noqa: E402

from manuscript_guard.cli import main  # noqa: E402
from manuscript_guard.contracts import load_project  # noqa: E402
from manuscript_guard.panel import client, ollama, terms  # noqa: E402
from manuscript_guard.panel.assistant import agreement as agreeing  # noqa: E402
from manuscript_guard.panel.assistant import as_data, custodian  # noqa: E402
from manuscript_guard.panel.custodian import send_signables  # noqa: E402
from manuscript_guard.panel.providers import ConfigError, Place  # noqa: E402
from manuscript_guard.sign_offs import holder, sign  # noqa: E402

EXAMPLE = Path(__file__).resolve().parent.parent / "example"
OPENAI = "openai/some-model"
HERE = "ollama/some-model"
CLOUD = "ollama/some-model-cloud"
LAB = "lab/some-model"
EVERYTHING = ("messages", "paper", "results", "references", "passages", "code")
NO_CODE = EVERYTHING[:-1]


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """The example's settings and its authors, which are all that is read here."""
    root = tmp_path / "paper"
    root.mkdir()
    for name in ("paper.yaml", "authors.yaml"):
        shutil.copy2(EXAMPLE / name, root / name)
    return root


@pytest.fixture(autouse=True)
def nothing_is_sent(monkeypatch) -> None:
    """Working out what a person is asked sends nothing, wherever the model is."""

    def refuse(*_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("a connection was asked for")

    monkeypatch.setattr(client, "default_transport", refuse)
    monkeypatch.setattr(ollama, "default_transport", refuse)


def settings(root: Path, **changes: Any) -> None:
    path = root / "paper.yaml"
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    document.update(changes)
    path.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")


def lab(root: Path, address: str = "https://llm.lab.invalid/v1") -> None:
    settings(root, review={"providers": {"lab": {"base_url": address, "key_env": "LAB_API_KEY"}}})


def asked(root: Path, model: str = OPENAI, **given: Any) -> agreeing.Agreement:
    project, _ = load_project(root)
    return agreeing.agreement(project, model, **given)


def letter(root: Path, model: str = OPENAI, number: int = 1) -> agreeing.LetterAgreement:
    project, _ = load_project(root)
    return agreeing.letter_agreement(project, model, number)


def a_round(root: Path, number: int = 1) -> None:
    folder = root / "revision"
    folder.mkdir(exist_ok=True)
    (folder / f"round-{number}.yaml").write_text("schema: x\n", encoding="utf-8")


def signs(root: Path, finding: str) -> bool:
    """The data custodian signs `finding`, as `sign` would have them, where it stands."""
    project, _ = load_project(root)
    person = holder(project, "data_custodian")
    assert person is not None
    for one in custodian.assistant_signables(project, finding):
        sign(project, one, person)
        return True
    return False


# --------------------------------------------------------------------- what the yes is to


def test_everything_the_assistant_may_read_is_named(project: Path) -> None:
    found = asked(project)
    assert found.kinds == EVERYTHING and found.left_out == () and found.stops == ()
    document = json.loads(as_data.sending(found))
    held(document, "assistant-sending")
    assert [one["kind"] for one in document["sends"]] == list(EVERYTHING)
    assert document["model"] == OPENAI and document["fingerprint"] == found.fingerprint
    to = document["to"]
    assert (to["provider"], to["host"]) == ("openai", "api.openai.com")
    assert to["base_url"] == "https://api.openai.com/v1" and to["goes"] == "third-party"
    assert to["terms"]["kept"] and to["terms"]["pages"]


def test_the_question_is_in_the_words_that_were_agreed_on(project: Path) -> None:
    document = json.loads(as_data.sending(asked(project)))
    assert [one["says"] for one in document["sends"]] == [
        "your messages", "the paper", "its results", "its references",
        "the passages kept from cited works", "the analysis code"]  # fmt: skip
    assert {one["kind"]: one["holds"] for one in document["sends"] if one["holds"]} == {
        "paper": "The paper holds its authors' names, the records of its reviews and its "
                 "co-authors' comments too, since the checks quote them.",
        "code": "The scripts that draw the figures are part of the code.",
    }  # fmt: skip
    assert document["never"] == ["your data files"]
    assert document["mind"] == (
        "Code can hold things nobody meant to send: a password with no name beside it, a "
        "patient's initials, a server's name, data typed in the script. They would go "
        "too.")  # fmt: skip
    assert document["can_leave_out"] == ["code"]
    assert document["asked"] == ("You are asked once per conversation, and again if the provider, "
                                 "the model or its terms change.")  # fmt: skip


def test_the_person_can_leave_the_code_out_and_nothing_else(project: Path) -> None:
    whole, without = asked(project), asked(project, leave_out=["code"])
    assert without.kinds == NO_CODE and without.fingerprint != whole.fingerprint
    [left] = without.left_out
    assert (left.kind, left.by) == ("code", "person")
    document = held(json.loads(as_data.sending(without)), "assistant-sending")
    assert document["mind"] is None and document["can_leave_out"] == ["code"]
    for kind in ("paper", "messages", "letter", "everything"):
        with pytest.raises(ConfigError, match=kind):
            asked(project, leave_out=[kind])


def test_the_same_question_has_the_same_fingerprint(project: Path) -> None:
    assert asked(project).fingerprint == asked(project).fingerprint
    # A setting that has nothing to do with it leaves the yes as it is.
    before = asked(project).fingerprint
    settings(project, keywords=["another", "word"])
    assert asked(project).fingerprint == before


# --------------------------------------------------------------- a yes to something else


def _another_address(root: Path, _patch: pytest.MonkeyPatch) -> str:
    lab(root, "https://elsewhere.lab.invalid/v1")
    return LAB


def _another_api(root: Path, _patch: pytest.MonkeyPatch) -> str:
    settings(root, review={"providers": {"lab": {
        "base_url": "https://llm.lab.invalid/v1", "key_env": "LAB_API_KEY",
        "api": "anthropic"}}})  # fmt: skip
    return LAB


def _another_model(_root: Path, _patch: pytest.MonkeyPatch) -> str:
    return "lab/another-model"


def _another_provider(root: Path, _patch: pytest.MonkeyPatch) -> str:
    return OPENAI


@pytest.mark.parametrize("change", [_another_address, _another_api, _another_model,
                                    _another_provider])  # fmt: skip
def test_a_yes_is_to_one_provider_address_and_model(project: Path, monkeypatch, change) -> None:
    lab(project)
    agreed = asked(project, LAB).fingerprint
    assert agreeing.refusal(asked(project, LAB), agreed) is None
    now = asked(project, change(project, monkeypatch))
    assert now.fingerprint != agreed
    assert "not what was agreed to" in str(agreeing.refusal(now, agreed))


@pytest.mark.parametrize("field, value", [
    ("kept", "for ever"), ("trained", "yes"), ("trains", "yes"), ("mind", "look out")])  # fmt: skip
def test_a_yes_is_to_the_terms_as_they_were(project: Path, monkeypatch, field, value) -> None:
    agreed = asked(project).fingerprint
    changed = copy.deepcopy(terms.recorded())
    changed["providers"]["openai"][field] = value
    monkeypatch.setattr(terms, "recorded", lambda: changed)
    assert "not what was agreed to" in str(agreeing.refusal(asked(project), agreed))


def test_the_same_terms_read_again_on_another_day_ask_nobody(project: Path, monkeypatch) -> None:
    agreed = asked(project).fingerprint
    again = copy.deepcopy(terms.recorded())
    again["read"] = again["read"].replace(year=again["read"].year + 1)
    monkeypatch.setattr(terms, "recorded", lambda: again)
    assert agreeing.refusal(asked(project), agreed) is None


def test_a_yes_with_the_code_left_out_does_not_stand_for_the_code(project: Path) -> None:
    without = asked(project, leave_out=["code"]).fingerprint
    assert "not what was agreed to" in str(agreeing.refusal(asked(project), without))


def test_a_yes_from_before_the_question_said_what_the_paper_holds_is_none(project: Path) -> None:
    """It was held by the names of the kinds alone, which are the same."""
    now = asked(project)
    before = agreeing._fingerprint("assistant", now.root, now.model, now.terms, now.model.name,
                                   None, list(now.kinds))  # fmt: skip
    assert "what is said of them changed since" in agreeing.refusal(now, before)


@pytest.mark.parametrize("words", ["KINDS", "HOLDS"])
@pytest.mark.parametrize("kind", ["paper", "code"])
def test_a_yes_is_to_the_words_it_was_asked_in(
    project: Path, monkeypatch, words: str, kind: str
) -> None:
    agreed = asked(project).fingerprint
    said = {**getattr(agreeing, words), kind: "something else"}
    monkeypatch.setattr(agreeing, words, said)
    assert agreeing.refusal(asked(project), agreed) is not None
    # What is said of a kind that does not go is no part of the yes.
    monkeypatch.undo()
    without = asked(project, leave_out=["code"]).fingerprint
    monkeypatch.setattr(agreeing, words, said)
    refused = agreeing.refusal(asked(project, leave_out=["code"]), without) is not None
    assert refused == (kind != "code")


def test_a_yes_for_one_paper_is_not_one_for_another(project: Path, tmp_path: Path) -> None:
    other = tmp_path / "another-paper"
    shutil.copytree(project, other)
    assert asked(other).fingerprint != asked(project).fingerprint


@pytest.mark.parametrize("agreed", [None, "", "yes", "0" * 64])
def test_no_yes_is_no_yes(project: Path, agreed: str | None) -> None:
    assert str(agreeing.refusal(asked(project), agreed)).startswith("nothing was sent")


# ------------------------------------------------------------------ the data custodian


def test_a_custodian_who_restricts_sending_is_asked_first(project: Path) -> None:
    """`review.models` names no provider here: the assistant's is held all the same."""
    restrict(project)
    found = asked(project)
    assert found.fingerprint is None
    [why] = found.stops
    assert "Cora Keeper" in why and "G11/custodian/send-to/openai`" in why
    # The code's signature is not asked for in the same breath: the paper's comes first.
    assert "send-code-to" not in why
    assert "nothing was sent" in str(agreeing.refusal(found, "0" * 64))
    held(json.loads(as_data.sending(found)), "assistant-sending")


def test_a_custodian_can_allow_the_paper_and_not_the_code(project: Path) -> None:
    restrict(project)
    assert signs(project, "G11/custodian/send-to/openai")
    found = asked(project)
    assert found.stops == () and found.kinds == NO_CODE
    [left] = found.left_out
    assert (left.kind, left.by) == ("code", "custodian")
    assert "G11/custodian/send-code-to/openai`" in left.why and "Cora Keeper" in left.why
    document = held(json.loads(as_data.sending(found)), "assistant-sending")
    assert document["can_leave_out"] == [], "it is out already, and not by the person"
    # The yes given now does not come to cover the code when the custodian signs for it.
    agreed = found.fingerprint
    assert signs(project, "G11/custodian/send-code-to/openai")
    now = asked(project)
    assert now.kinds == EVERYTHING and now.left_out == ()
    assert "not what was agreed to" in str(agreeing.refusal(now, agreed))
    assert agreeing.refusal(asked(project, leave_out=["code"]), agreed) is None


def test_a_signature_for_the_code_alone_sends_nothing(project: Path) -> None:
    restrict(project)
    assert signs(project, "G11/custodian/send-code-to/openai")
    assert asked(project).fingerprint is None


def test_the_signature_given_for_the_panel_covers_the_paper_for_the_assistant(
    project: Path,
) -> None:
    """Nobody signs again for what they signed already (Basile, 2026-12-28)."""
    restrict(project)
    settings(project, review={"models": [OPENAI]})
    loaded, _ = load_project(project)
    [panel_s] = send_signables(loaded)
    person = holder(loaded, "data_custodian")
    assert person is not None
    sign(loaded, panel_s, person)
    assert asked(project, "openai/another-model").kinds == NO_CODE
    # And it is offered once: `sign` finds it where it always did.
    assert custodian.assistant_signables(loaded, panel_s.id) == []


def test_a_signature_is_for_the_address_it_was_given_for(project: Path) -> None:
    restrict(project)
    lab(project)
    for what in ("send-to", "send-code-to"):
        assert signs(project, f"G11/custodian/{what}/lab")
    assert asked(project, LAB).kinds == EVERYTHING
    lab(project, "https://elsewhere.lab.invalid/v1")
    [why] = asked(project, LAB).stops
    assert "changed since" in why


def test_a_signature_withdrawn_stops_a_conversation_under_way(project: Path) -> None:
    restrict(project)
    signs(project, "G11/custodian/send-to/openai")
    agreed = asked(project).fingerprint
    for path in (project / "approvals" / "sign-offs").glob("*send-to*"):
        path.unlink()
    refused = str(agreeing.refusal(asked(project), agreed))
    assert refused.startswith("nothing was sent") and "Cora Keeper" in refused


@pytest.mark.parametrize("listed", [[], [OPENAI]], ids=["not-listed", "listed"])
def test_the_custodian_signs_for_the_code_by_the_command_they_are_told(
    project: Path, capsys, listed: list[str]
) -> None:
    """`sign` takes the ids that the assistant's own words name, whether or not the panel has
    the provider in `review.models`. Nobody else can give either."""

    def runs(finding: str, name: str) -> int:
        return main(["sign", str(project), "--as", name, "--finding", finding])

    paper, code = "G11/custodian/send-to/openai", "G11/custodian/send-code-to/openai"
    assert runs(code, "Cora Keeper") == 2, "nothing is restricted, so there is nothing to sign"
    restrict(project)
    settings(project, review={"models": listed})
    assert f"{paper}`" in asked(project).stops[0]
    assert runs(paper, "Ada Example") == 2 and asked(project).stops
    assert runs(paper, "Cora Keeper") == 0 and asked(project).kinds == NO_CODE
    assert f"{code}`" in asked(project).left_out[0].why
    assert runs(code, "Ada Example") == 2 and asked(project).kinds == NO_CODE
    capsys.readouterr()
    assert runs(code, "Cora Keeper") == 0 and asked(project).kinds == EVERYTHING
    assert f"signed off {code}" in capsys.readouterr().out


def test_a_sign_off_that_cannot_be_read_is_said_to_be_so_and_no_more(project: Path) -> None:
    restrict(project)
    assert signs(project, "G11/custodian/send-to/openai")
    [path] = (project / "approvals" / "sign-offs").glob("*send-to*")
    path.write_text("signed: [", encoding="utf-8")
    [why] = asked(project).stops
    assert "None" not in why and why.endswith(".")


def test_what_can_be_signed_is_what_there_is(project: Path) -> None:
    loaded, _ = load_project(project)
    assert custodian.assistant_signables(loaded, "G11/custodian/send-to/openai") == []
    restrict(project)
    loaded, _ = load_project(project)
    for finding in ("G11/custodian/send-to/nobody", "G11/custodian/send-code-to/",
                    "G11/custodian/openai", "G11/custodian/send-to/openai/more"):  # fmt: skip
        assert custodian.assistant_signables(loaded, finding) == [], finding


# ------------------------------------------------------------------------------- Ollama


def said_by_ollama(monkeypatch, **row: Any) -> None:
    """The Ollama here lists `some-model` with these fields."""
    listed = {"models": [{"name": "some-model:latest", **row}]}
    monkeypatch.setattr(ollama, "_answer", lambda *_: json.dumps(listed).encode())
    monkeypatch.delenv(ollama.NO_OLLAMA, raising=False)


def test_a_model_that_runs_here_needs_no_custodian_and_sends_nothing_out(
    project: Path, monkeypatch
) -> None:
    said_by_ollama(monkeypatch, capabilities=["completion", "tools"])
    restrict(project)
    found = asked(project, HERE)
    assert found.kinds == EVERYTHING and found.stops == ()
    document = held(json.loads(as_data.sending(found)), "assistant-sending")
    assert document["to"]["goes"] == "this-machine"
    assert document["to"]["terms"]["kept"].startswith("nothing leaves the machine")
    assert document["mind"] is None, "nothing goes anywhere"
    assert document["tools"] == "yes"


def test_a_server_the_author_adds_here_may_pass_the_code_on(project: Path) -> None:
    """A router or a tunnel stands at such an address, and nobody asked it."""
    lab(project, "http://localhost:4000/v1")
    document = held(json.loads(as_data.sending(asked(project, LAB))), "assistant-sending")
    assert "code" in [one["kind"] for one in document["sends"]] and document["mind"]
    without = asked(project, LAB, leave_out=["code"])
    assert json.loads(as_data.sending(without))["mind"] is None


def test_an_ollama_model_that_is_passed_on_is_held_as_one_that_leaves(
    project: Path, monkeypatch
) -> None:
    said_by_ollama(monkeypatch, remote_host="https://ollama.com:443", remote_model="big")
    restrict(project)
    [why] = asked(project, HERE).stops
    assert "Ollama's servers" in why and "G11/custodian/send-to/ollama`" in why
    for what in ("send-to", "send-code-to"):
        assert signs(project, f"G11/custodian/{what}/ollama")
    found = asked(project, HERE)
    assert found.kinds == EVERYTHING
    document = json.loads(as_data.sending(found))
    assert document["to"]["goes"] == "passed-on" and document["to"]["terms"] is not None
    assert document["mind"]


def test_a_model_that_moves_from_here_to_elsewhere_is_another_question(
    project: Path, monkeypatch
) -> None:
    said_by_ollama(monkeypatch)
    agreed = asked(project, HERE).fingerprint
    said_by_ollama(monkeypatch, remote_host="https://ollama.com:443", remote_model="big")
    assert "not what was agreed to" in str(agreeing.refusal(asked(project, HERE), agreed))
    # From one host to another, of whose terms nothing is known either way.
    said_by_ollama(monkeypatch, remote_host="https://one.example", remote_model="big")
    agreed = asked(project, HERE).fingerprint
    said_by_ollama(monkeypatch, remote_host="https://two.example", remote_model="big")
    assert "not what was agreed to" in str(agreeing.refusal(asked(project, HERE), agreed))


def kept_words(root: Path) -> list[str]:
    """What each sign-off in the paper's folder says was signed."""
    return [str(yaml.safe_load(path.read_text(encoding="utf-8"))["said"])
            for path in sorted((root / "approvals" / "sign-offs").glob("*.yaml"))]  # fmt: skip


@pytest.mark.parametrize("listed, host, says", [
    ([], "https://ollama.com:443", "may pass it on to Ollama's servers"),
    ([HERE], "https://ollama.com:443", "and on to Ollama's servers"),
    ([HERE], "https://models.example", "and on to models.example")])  # fmt: skip
def test_the_custodian_signs_a_text_that_says_where_it_goes(
    project: Path, monkeypatch, listed: list[str], host: str, says: str
) -> None:
    """The record is what somebody reads later. It named this computer's own address alone, for
    a paper that went on to Ollama's servers (round 1 of #1314)."""
    said_by_ollama(monkeypatch, remote_host=host, remote_model="big")
    restrict(project)
    settings(project, review={"models": listed})
    for what in ("send-to", "send-code-to"):
        assert main(["sign", str(project), "--as", "Cora Keeper",
                     "--finding", f"G11/custodian/{what}/ollama"]) == 0  # fmt: skip
    assert asked(project, HERE).kinds == EVERYTHING
    kept = kept_words(project)
    assert len(kept) == 2 and all(says in one for one in kept), kept


def test_a_server_the_author_adds_here_is_said_to_pass_a_cloud_model_on(project: Path) -> None:
    """A second Ollama at another port, say. The panel's own words are these too."""
    cloud = f"{LAB}-cloud"
    settings(project, review={"models": [cloud], "providers": {"lab": {
        "base_url": "http://localhost:4000/v1", "key_env": "LAB_API_KEY"}}})  # fmt: skip
    restrict(project)
    says = "localhost:4000 and on to Ollama's servers"
    assert says in asked(project, cloud).stops[0]
    for what in ("send-to", "send-code-to"):
        assert main(["sign", str(project), "--as", "Cora Keeper",
                     "--finding", f"G11/custodian/{what}/lab"]) == 0  # fmt: skip
    kept = kept_words(project)
    assert len(kept) == 2 and all(says in one for one in kept), kept
    assert asked(project, cloud).kinds == EVERYTHING


def test_the_letter_s_yes_holds_for_another_model_that_goes_to_the_same_address(
    project: Path, monkeypatch
) -> None:
    def goes(name: str, host: str | None = None) -> dict[str, Any]:
        away = {"remote_host": host, "remote_model": f"{name}-there"} if host else {}
        return {"name": f"{name}:latest", **away}

    servers, lab_s = "https://ollama.com:443", "https://gpu.lab.example:443"
    rows = [goes("here"), goes("also-here"), goes("away", servers), goes("also-away", servers),
            goes("lab", lab_s)]  # fmt: skip
    monkeypatch.setattr(ollama, "_answer", lambda *_: json.dumps({"models": rows}).encode())
    monkeypatch.delenv(ollama.NO_OLLAMA, raising=False)
    a_round(project)

    def yes(name: str) -> str:
        found = letter(project, f"ollama/{name}").fingerprint
        assert found is not None, name
        return found

    assert yes("here") == yes("also-here")
    assert yes("away") == yes("also-away")
    assert yes("one-cloud") == yes("two-cloud")
    assert len({yes(name) for name in ("here", "away", "lab", "one-cloud")}) == 4


def test_nobody_signs_for_ollama_s_servers_where_the_paper_names_models_that_stay(
    project: Path, monkeypatch
) -> None:
    """The custodian knows a paper read by a model of this computer. `sign` says that there is
    nothing to sign, as it does for the panel, until the paper names the one that leaves."""
    said_by_ollama(monkeypatch)
    restrict(project)
    settings(project, review={"models": [HERE]})

    def runs(what: str) -> int:
        return main(["sign", str(project), "--as", "Cora Keeper",
                     "--finding", f"G11/custodian/{what}/ollama"])  # fmt: skip

    assert asked(project, HERE).kinds == EVERYTHING
    assert runs("send-to") == runs("send-code-to") == 2
    [why] = asked(project, CLOUD).stops
    assert f"list {CLOUD} in review.models" in why and "sign --as" not in why
    settings(project, review={"models": [HERE, CLOUD]})
    assert runs("send-to") == runs("send-code-to") == 0
    assert asked(project, CLOUD).kinds == EVERYTHING


def test_all_that_ollama_says_of_a_model_it_passes_on_is_what_was_agreed_to(
    project: Path, monkeypatch
) -> None:
    """The yes is to exactly this model: another one behind the same name is another question."""
    a_round(project)

    def passed(host: str, name: str) -> tuple[Any, Any]:
        said_by_ollama(monkeypatch, remote_host=host, remote_model=name)
        return asked(project, HERE).fingerprint, letter(project, HERE).fingerprint

    first, of_letter = passed("https://ollama.com:443", "big")
    assert passed("https://ollama.com:443", "big") == (first, of_letter)
    # The letter's yes is to who is given it, and that is the same.
    assert passed("https://ollama.com:443", "other")[0] != first
    assert passed("https://ollama.com:443", "other")[1] == of_letter
    for host in ("http://ollama.com:443", "https://ollama.com:8443"):
        found, letter_s = passed(host, "big")
        assert found != first and letter_s != of_letter, host


def test_a_host_the_signature_cannot_name_is_said_with_a_way_through(
    project: Path, monkeypatch
) -> None:
    """Ollama can pass a model on to another host than its own. The signature offered where
    `review.models` does not list the model is for Ollama's servers alone."""
    said_by_ollama(monkeypatch, remote_host="https://models.example", remote_model="big")
    restrict(project)
    signs(project, "G11/custodian/send-to/ollama")
    [why] = asked(project, HERE).stops
    assert "models.example" in why and "list ollama/some-model in review.models" in why
    settings(project, review={"models": [HERE]})
    [why] = asked(project, HERE).stops
    assert "signed" in why and "send-to/ollama`" in why, "and then it can be signed for"
    # The panel's own signature, for that host and Ollama's servers, covers a model of either.
    settings(project, review={"models": [HERE, CLOUD]})
    loaded, _ = load_project(project)
    [both] = send_signables(loaded)
    person = holder(loaded, "data_custodian")
    assert person is not None
    sign(loaded, both, person)
    for model in (HERE, CLOUD):
        assert asked(project, model).kinds == NO_CODE, model


def test_an_ollama_that_does_not_say_where_a_model_runs_stops_it(project: Path) -> None:
    """The suite switches the question off, as if Ollama were not there."""
    found = asked(project, HERE)
    assert found.fingerprint is None
    [why] = found.stops
    assert "not known whether" in why and "some-model" in why
    document = held(json.loads(as_data.sending(found)), "assistant-sending")
    assert document["to"]["goes"] == "not-known" and document["fingerprint"] is None


@pytest.mark.parametrize("capabilities, tools", [
    (["completion", "tools"], "yes"), (["completion"], "no"), (None, "not-known"),
    ("tools", "not-known"), ([], "not-known")])  # fmt: skip
def test_ollama_says_whether_a_model_can_use_tools(
    project: Path, monkeypatch, capabilities, tools
) -> None:
    said_by_ollama(monkeypatch, **({} if capabilities is None else {"capabilities": capabilities}))
    found = asked(project, HERE)
    assert json.loads(as_data.sending(found))["tools"] == tools
    assert bool(found.stops) == (tools == "no")
    if found.stops:
        assert "some-model cannot use tools" in found.stops[0] and found.fingerprint is None


def test_of_any_other_provider_it_is_not_known_before_the_first_turn(project: Path) -> None:
    assert json.loads(as_data.sending(asked(project)))["tools"] == "not-known"


def test_what_ollama_says_of_tools_changes_nothing_of_where_a_model_runs() -> None:
    assert Place(tools=True) == Place() == Place(tools=False)


# --------------------------------------------------------------------- the journal's letter


def test_the_letter_has_a_yes_of_its_own(project: Path) -> None:
    a_round(project)
    found = letter(project)
    document = held(json.loads(as_data.letter(found)), "assistant-letter")
    assert document["round"] == 1 and document["to"]["provider"] == "openai"
    assert "confidential" in document["mind"] and "journal's rules" in document["mind"]
    assert found.fingerprint == document["fingerprint"]
    assert found.fingerprint != asked(project).fingerprint
    assert "not what was agreed to" in str(
        agreeing.refusal(found, asked(project).fingerprint)
    ), "the yes for the conversation is not one for the letter"


def test_the_letter_s_yes_is_for_one_round_and_one_provider(project: Path) -> None:
    a_round(project, 1)
    a_round(project, 2)
    lab(project)
    agreed = letter(project).fingerprint
    assert agreeing.refusal(letter(project), agreed) is None
    assert agreeing.refusal(letter(project, "openai/another-model"), agreed) is None
    for other in (letter(project, number=2), letter(project, LAB)):
        assert "not what was agreed to" in str(agreeing.refusal(other, agreed))
    at_the_lab = letter(project, LAB).fingerprint
    lab(project, "https://elsewhere.lab.invalid/v1")
    assert "not what was agreed to" in str(agreeing.refusal(letter(project, LAB), at_the_lab))


def test_a_letter_there_is_not_and_one_the_custodian_keeps(project: Path) -> None:
    [why] = letter(project, number=3).stops
    assert "round 3" in why
    a_round(project)
    restrict(project)
    [why] = letter(project).stops
    assert "G11/custodian/send-to/openai`" in why and letter(project).fingerprint is None


# ------------------------------------------------------------- what is refused, and kept out


@pytest.mark.parametrize("name", ["", "openai", "openai/", "openai/ x", "nobody/x", "/x"])
def test_a_model_is_named_as_the_panel_names_one(project: Path, name: str) -> None:
    with pytest.raises(ConfigError) as refused:
        asked(project, name)
    assert "review.models" not in str(refused.value), "it was not read there"


def test_no_key_is_in_what_the_person_is_asked(project: Path, monkeypatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", KEY_A)
    a_round(project)
    found, about = asked(project), letter(project)
    document = as_data.sending(found)
    assert json.loads(document)["to"]["key"] == {"variable": "OPENAI_API_KEY"}
    for text in (document, as_data.letter(about), repr(found), repr(about)):
        assert KEY_A not in text
    # Nor does a yes hang on the key: another one of the same provider's is not another provider.
    monkeypatch.setenv("OPENAI_API_KEY", KEY_A[::-1])
    assert asked(project).fingerprint == found.fingerprint


def test_a_provider_with_no_key_says_so(project: Path, monkeypatch) -> None:
    ollama_runs_them_here(monkeypatch)
    assert json.loads(as_data.sending(asked(project, HERE)))["to"]["key"] is None
