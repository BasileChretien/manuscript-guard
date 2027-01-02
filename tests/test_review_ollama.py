"""Whether a model of Ollama's keeps the paper on this computer, as that Ollama says it.

Ollama serves its cloud models at the address of those it runs here, and passes what they are
sent on to its own servers. It names them `-cloud`, and a copy of one under another name
(`ollama cp gpt-oss:120b-cloud mine`) is passed on all the same: the statement said that the
paper stayed here. Ollama itself says of each model where it runs, at its address on this
computer, so it is asked, and what it does not say is never said to stay.

Each test here talks to a server that stands in for Ollama on a loopback port. The built-in
Ollama is given that port, so the question and the requests go there, and nothing leaves the
machine. Skipped where a loopback connection is not allowed.
"""

from __future__ import annotations

import json
import re
import shutil
import sys
import threading
from collections.abc import Iterator
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_review_data import said  # noqa: E402
from test_review_run import KEY_A, answer, configure, readings, reply_text  # noqa: E402

from manuscript_guard.cli import main  # noqa: E402
from manuscript_guard.contracts import load_project  # noqa: E402
from manuscript_guard.panel import client, commands, custodian, ollama, providers  # noqa: E402
from manuscript_guard.panel.client import HttpRequest, TransportError  # noqa: E402
from manuscript_guard.panel.terms import terms_of  # noqa: E402

#: A copy of a cloud model, under a name that does not say it, and a model that runs here.
COPY, HERE = "ollama/mine", "ollama/model-l"
ELSEWHERE = {"remote_model": "gpt-oss:120b", "remote_host": "https://ollama.com:443"}
LISTED = [{"name": "mine:latest", "model": "mine:latest", "size": 384, **ELSEWHERE},
          {"name": "model-l:latest", "model": "model-l:latest", "size": 4_900_000_000}]  # fmt: skip
STAYS = "this machine; nothing leaves it unless the server there passes it on"


class _StandIn(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 - the name http.server looks for
        self._answer(b"")

    def do_POST(self) -> None:  # noqa: N802
        self._answer(self.rfile.read(int(self.headers.get("Content-Length", "0"))))

    def _answer(self, body: bytes) -> None:
        self.server.seen.append((self.command, self.path, dict(self.headers.items()), body))
        status, headers, payload = self.server.respond(self.path)
        try:
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except ConnectionError:
            pass  # the question was given up, which is what the time limit is for

    def log_message(self, *args) -> None:
        pass


class Ollama:
    """The stand-in: what it lists, and what it was asked and sent."""

    def __init__(self, httpd: ThreadingHTTPServer) -> None:
        self.httpd = httpd
        self.url = f"http://127.0.0.1:{httpd.server_address[1]}"
        self.models: list[dict[str, Any]] = LISTED
        httpd.seen = []
        httpd.respond = self.respond

    def respond(self, path: str) -> tuple[int, dict[str, str], bytes]:
        if path == "/api/tags":
            return 200, {}, json.dumps({"models": self.models}).encode()
        return 200, {}, answer(reply_text()).body

    @property
    def questions(self) -> list[tuple]:
        return [one for one in self.httpd.seen if one[1].startswith("/api/")]

    @property
    def requests(self) -> list[tuple]:
        """What it was sent of the paper."""
        return [one for one in self.httpd.seen if not one[1].startswith("/api/")]

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


def _listening() -> Iterator[Ollama]:
    try:
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), _StandIn)
    except OSError as exc:  # pragma: no cover - depends on the machine
        pytest.skip(f"cannot listen on a loopback port: {exc}")
    httpd.daemon_threads = True
    here = Ollama(httpd)
    threading.Thread(target=httpd.serve_forever, args=(0.02,), daemon=True).start()
    try:
        client.default_transport(HttpRequest(here.url + "/probe", {}, b"{}"), 5)
    except TransportError as exc:  # pragma: no cover - depends on the machine
        here.stop()
        pytest.skip(f"loopback connections are not allowed here: {exc}")
    httpd.seen.clear()
    yield here
    here.stop()


@pytest.fixture
def standing_in(monkeypatch) -> Iterator[Ollama]:
    """The built-in Ollama, for the length of a test: the stand-in, asked as the real one is."""
    monkeypatch.delenv(ollama.NO_OLLAMA)
    for here in _listening():
        built_in = replace(providers.PRESETS["ollama"], base_url=here.url + "/v1")
        monkeypatch.setitem(providers.PRESETS, "ollama", built_in)
        monkeypatch.setenv("OPENAI_API_KEY", KEY_A)
        yield here


@pytest.fixture
def paper(project: Path) -> Path:
    shutil.rmtree(project / "review")
    return project


def restrict(root: Path) -> None:
    """The data custodian restricts where the paper may go, and authors.yaml names them."""
    settings = root / "paper.yaml"
    settings.write_text(settings.read_text(encoding="utf-8")
                        + "custodian: {restricts_sending: true}\n", encoding="utf-8")  # fmt: skip
    authors = root / "authors.yaml"
    document = yaml.safe_load(authors.read_text(encoding="utf-8"))
    document.setdefault("roles", {})["data_custodian"] = {"name": "Cora Keeper"}
    authors.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")


def authorise(root: Path) -> int:
    return main(["sign", str(root), "--as", "Cora Keeper",
                 "--finding", "G11/custodian/send-to/ollama"])  # fmt: skip


def printed(capsys, *argv: str, code: int = 0) -> tuple[str, str]:
    """What `review` prints, and what it says on standard error."""
    capsys.readouterr()
    assert main(["review", *argv]) == code
    found = capsys.readouterr()
    return found.out, found.err


def terms_said(out: str) -> None:
    """The statement gives the terms of Ollama's cloud, whole and once."""
    assert out.count("Terms of") == 1
    cloud = terms_of(providers.PRESETS["ollama"], passed_on=True)
    said = " ".join(out[out.index("Terms of Ollama cloud"):].split())
    for held in (cloud["read"], cloud["kept"], f"used to train models: {cloud['trained']}",
                 *(page["url"] for page in cloud["pages"])):  # fmt: skip
        assert held in said, held


def row(text: str, name: str = "ollama") -> str:
    """Where the statement says that a provider's calls go."""
    return next(line for line in text.splitlines() if re.match(rf"  {name} +\S+:?\d* ", line))


# --------------------------------------------------------------------- what is said of a copy


def test_the_statement_says_that_a_renamed_cloud_model_leaves(
    paper: Path, standing_in: Ollama, capsys
) -> None:
    configure(paper, COPY)
    out, _err = printed(capsys, str(paper), "--run", "--dry-run")
    where = row(out)
    assert "all 4 leave this machine through Ollama's servers (mine)" in where
    assert "stay" not in where and "nothing leaves it" not in where
    terms_said(out)
    assert standing_in.requests == [], "a dry run sends nothing of the paper"


def test_the_statement_still_says_that_a_model_ollama_runs_here_stays(
    paper: Path, standing_in: Ollama, capsys
) -> None:
    configure(paper, HERE)
    out, _err = printed(capsys, str(paper), "--run", "--dry-run")
    assert STAYS in row(out) and "not known" not in out and "A run would send nothing" not in out
    assert "Terms of" not in out, "nobody else reads it"
    assert "share the model's context window" in " ".join(out.split())


def test_the_copy_and_the_model_that_stays_are_told_apart_in_one_statement(
    paper: Path, standing_in: Ollama, capsys
) -> None:
    configure(paper, HERE, COPY)
    where = row(printed(capsys, str(paper), "--run", "--dry-run")[0])
    assert "4 of these 8 calls (mine) leave this machine through Ollama's servers" in where
    assert "the rest stay" in where and "model-l" not in where


def test_the_terms_are_given_once_for_a_copy_and_a_model_not_known(
    paper: Path, standing_in: Ollama, capsys
) -> None:
    configure(paper, COPY, "ollama/not-pulled")
    terms_said(printed(capsys, str(paper), "--run", "--dry-run")[0])


def test_the_list_of_providers_says_it_of_each_model(
    paper: Path, standing_in: Ollama, capsys
) -> None:
    configure(paper, COPY, HERE)
    out, _err = printed(capsys, str(paper), "--providers")
    lines = {name: next(line for line in out.splitlines() if name in line) for name in (COPY, HERE)}
    assert "leaves this machine through Ollama's servers" in lines[COPY]
    assert lines[HERE].split() == [HERE, "ready"]


def test_both_documents_say_where_each_goes_and_on_whose_terms(
    paper: Path, standing_in: Ollama, capsys
) -> None:
    configure(paper, COPY, HERE)
    listed = {one["reader"]: one for one in said(capsys, str(paper), "--providers")["models"]}
    assert (listed[COPY]["goes"], listed[HERE]["goes"]) == ("passed-on", "this-machine")
    assert listed[COPY]["terms"]["who"] == "Ollama cloud"
    assert listed[HERE]["terms"]["who"] == "Ollama on your machine"
    assert listed[COPY]["where"] == "leaves this machine through Ollama's servers"
    assert listed[HERE]["where"] == STAYS

    document = said(capsys, str(paper), "--run", "--dry-run")
    (to,) = document["to"]
    assert (to["goes"], to["calls_passed_on"], to["calls"]) == ("passed-on", 4, 8)
    assert to["terms"]["who"] == "Ollama cloud" and "Ollama's servers (mine)" not in to["host"]
    assert "leave this machine through Ollama's servers" in to["where"]
    assert {one["reader"]: one["goes"] for one in document["calls"]} == {
        COPY: "passed-on", HERE: "this-machine"}  # fmt: skip
    assert document["stops"] == []


@pytest.mark.parametrize(
    "model, elsewhere", [(COPY, True), (HERE, False)], ids=["a copy", "one that runs here"]
)
def test_the_question_before_a_send_names_whom_it_is_passed_to(
    paper: Path, standing_in: Ollama, monkeypatch, capsys, model: str, elsewhere: bool
) -> None:
    configure(paper, model)
    _out, err = printed(capsys, str(paper), "--run", code=2)
    assert ("and on to Ollama's servers" in err) is elsewhere, "what a run with no yes says"

    asked: list[str] = []
    monkeypatch.setattr(commands, "interactive", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt="": asked.append(prompt) or "no")
    printed(capsys, str(paper), "--run", code=2)
    assert len(asked) == 1 and ("and on to Ollama's servers" in asked[0]) is elsewhere
    assert standing_in.requests == [] and readings(paper) == []


# --------------------------------------------------------------------- the data custodian


def test_the_custodian_s_rule_stops_a_copy_and_lets_a_model_that_stays_through(
    paper: Path, standing_in: Ollama, capsys
) -> None:
    configure(paper, COPY)
    restrict(paper)
    _out, err = printed(capsys, str(paper), "--run", "--yes", code=2)
    assert "restricts where the manuscript" in err and "and on to Ollama's servers" in err
    assert standing_in.requests == [] and not (paper / "review").exists()
    (stopped,) = said(capsys, str(paper), "--run", "--dry-run")["stops"]
    assert "and on to Ollama's servers" in stopped

    # The custodian authorises it as they do a model named as Ollama names its cloud's.
    assert authorise(paper) == 0
    printed(capsys, str(paper), "--run", "--yes")
    assert len(standing_in.requests) == 4


def test_a_model_that_stays_needs_no_word_of_the_custodian_s(
    paper: Path, standing_in: Ollama, capsys
) -> None:
    configure(paper, HERE)
    restrict(paper)
    printed(capsys, str(paper), "--run", "--yes")
    assert len(standing_in.requests) == 4 and len(readings(paper)) == 4
    assert authorise(paper) == 2, "there is nothing to authorise"


LAB, CLOUD, UNLISTED = "https://gpu.lab.example:443", "https://ollama.com:443", None


@pytest.mark.parametrize(
    "hosts",
    [[LAB], [CLOUD], [UNLISTED], [LAB, CLOUD], [LAB, UNLISTED], [CLOUD, UNLISTED],
     [LAB, CLOUD, UNLISTED]],
    ids=["a lab's", "Ollama's", "not known", "a lab's and Ollama's", "a lab's and not known",
         "Ollama's and not known", "all three"],
)  # fmt: skip
def test_the_custodian_reads_each_host_that_they_sign_for(
    paper: Path, standing_in: Ollama, hosts: list[str | None]
) -> None:
    """A model Ollama does not list may come to be a copy of its cloud's, and what is signed
    covers that. Beside one passed on to a lab's server, the text named the lab's alone, and
    the paper then went to Ollama's servers on that sign-off (round 1 of #1298)."""
    models = {f"model-{at}": host for at, host in enumerate(hosts)}
    unlisted = {name: CLOUD for name, host in models.items() if host is UNLISTED}
    configure(paper, *(f"ollama/{name}" for name in models))
    restrict(paper)
    standing_in.models = [{"name": f"{name}:latest", "remote_model": "m", "remote_host": host}
                          for name, host in models.items() if host]  # fmt: skip
    (signed,) = custodian.send_signables(load_project(paper)[0])
    said = signed.findings[0].message
    assert said.count("gpu.lab.example") == (LAB in hosts), said
    assert said.count("Ollama's servers") == (CLOUD in hosts or UNLISTED in hosts), said
    # What is not listed is signed for as Ollama's own, so it asks for no other word later.
    standing_in.models = [{"name": f"{name}:latest", "remote_model": "m", "remote_host": host}
                          for name, host in {**models, **unlisted}.items()]
    (later,) = custodian.send_signables(load_project(paper)[0])
    assert later.digest == signed.digest


def test_a_model_nobody_asked_ollama_about_is_not_taken_to_stay(standing_in: Ollama) -> None:
    """Whatever forgets to ask is told so: it is not said to stay, and the rule holds it."""
    listed = {"review": {"models": [HERE]}}
    (unasked,) = providers.configured_models(listed)
    assert providers.untold(unasked) and custodian.leaves(unasked)
    (told,) = ollama.located([unasked])
    assert providers.untold(told) is None and not custodian.leaves(told)
    assert told == unasked, "it is the same model"


# --------------------------------------------------------------------- where Ollama says nothing


def test_where_ollama_is_off_it_is_said_that_it_is_not_known(
    paper: Path, standing_in: Ollama, capsys
) -> None:
    """The dry run is shown all the same, and says that a run would send nothing."""
    configure(paper, HERE)
    standing_in.stop()
    out, _err = printed(capsys, str(paper), "--run", "--dry-run")
    where = row(out)
    assert "it is not known whether all 4 stay on this machine: Ollama did not answer" in where
    assert "(model-l)" in where and "nothing leaves it" not in where
    terms_said(out)
    assert "A run would send nothing: Ollama did not answer" in out and "Start Ollama" in out
    assert len(list((paper / "build" / "review" / "round-1" / "dry-run").glob("*.json"))) == 4

    out, _err = printed(capsys, str(paper), "--providers")
    line = next(line for line in out.splitlines() if HERE in line)
    assert "not known whether it stays on this machine: Ollama did not answer" in line


def test_where_ollama_is_off_the_documents_say_so_with_the_terms_of_its_cloud(
    paper: Path, standing_in: Ollama, capsys
) -> None:
    configure(paper, HERE)
    standing_in.stop()
    (model,) = said(capsys, str(paper), "--providers")["models"]
    assert model["goes"] == "not-known" and "Ollama did not answer" in model["where"]
    assert model["terms"]["who"] == "Ollama cloud", "the terms of whom it may be passed to"

    document = said(capsys, str(paper), "--run", "--dry-run")
    (to,) = document["to"]
    assert (to["goes"], to["calls_passed_on"]) == ("not-known", 0)
    assert to["terms"]["who"] == "Ollama cloud" and "not known" in to["where"]
    assert {one["goes"] for one in document["calls"]} == {"not-known"}
    assert len(document["stops"]) == 1 and "Ollama did not answer" in document["stops"][0]


def test_a_run_sends_nothing_to_anybody_until_ollama_has_said(
    paper: Path, standing_in: Ollama, monkeypatch, capsys
) -> None:
    """Basile, 2026-12-27: with `--yes` nobody reads the statement, and an Ollama that is off
    could read no paper. The other providers wait too, as they do for a key that is not set."""
    sent: list = []

    def send(request: HttpRequest, timeout: float) -> client.HttpResponse:
        sent.append(request)
        return answer(reply_text())

    monkeypatch.setattr(client, "default_transport", send)
    configure(paper, "openai/model-a", HERE)
    standing_in.models = []
    _out, err = printed(capsys, str(paper), "--run", "--yes", code=2)
    assert "nothing was sent. Ollama does not list model-l" in err
    assert "`ollama list`" in err and sent == [] and not (paper / "review").exists()

    standing_in.models = LISTED
    printed(capsys, str(paper), "--run", "--yes")
    assert len(sent) == 8, "once Ollama has said, the same command sends"


def test_a_design_round_says_it_of_the_plan(
    paper: Path, standing_in: Ollama, capsys
) -> None:
    configure(paper, COPY)
    design = (str(paper), "--design", "--run")
    where = row(printed(capsys, *design, "--dry-run")[0])
    assert "leave this machine through Ollama's servers (mine)" in where
    standing_in.models = []
    _out, err = printed(capsys, *design, "--yes", code=2)
    assert "not known whether the plan would stay on this machine with mine" in err
    assert standing_in.requests == [] and not (paper / "review").exists()


def test_an_ollama_that_is_not_asked_is_not_said_to_be_off(
    paper: Path, standing_in: Ollama, monkeypatch, capsys
) -> None:
    """With the variable set that keeps the question from being asked, starting Ollama changes
    nothing: the message names the variable (round 1 of #1298)."""
    monkeypatch.setenv(ollama.NO_OLLAMA, "1")
    configure(paper, HERE)
    _out, err = printed(capsys, str(paper), "--run", "--yes", code=2)
    assert f"{ollama.NO_OLLAMA} is set" in err and f"Unset {ollama.NO_OLLAMA}" in err
    assert "did not answer" not in err and "Start Ollama" not in err
    assert standing_in.httpd.seen == []


def _with(**row: object) -> bytes:
    return json.dumps({"models": [{"name": "model-l:latest", **row}]}).encode()


@pytest.mark.parametrize(
    "status, headers, payload",
    [
        (200, {}, b"<html>Another program</html>"),
        (200, {}, b"[]"),
        (200, {}, b'{"models": null}'),
        (200, {}, b'{"models": ["model-l:latest"]}'),
        (200, {}, b'{"models": [{"name": 7}]}'),
        (500, {}, _with()),
        (302, {"Location": "/elsewhere"}, b""),
        (200, {}, _with(remote_host="not an address")),
        (200, {}, _with(remote_host=["https://ollama.com"])),
        (200, {}, _with(remote_host="https://ollama.com\x1b[2K")),
        (200, {}, _with(remote_model="gpt-oss:120b")),
    ],
    ids=["not JSON", "another shape", "no list", "a row that is no row", "a name that is none",
         "an error", "a redirect", "a host that is none", "a host that is a list",
         "a host a terminal would act on", "a model elsewhere and no host"],
)  # fmt: skip
def test_an_answer_that_cannot_be_read_is_never_taken_to_say_that_it_stays(
    paper: Path, standing_in: Ollama, capsys, status: int, headers: dict, payload: bytes
) -> None:
    configure(paper, HERE)
    standing_in.httpd.respond = lambda path: (
        (status, headers, payload) if path == "/api/tags" else (200, {}, _with())
    )
    (model,) = said(capsys, str(paper), "--providers")["models"]
    assert model["goes"] == "not-known", model
    assert [path for _method, path, *_ in standing_in.httpd.seen] == ["/api/tags"]
    printed(capsys, str(paper), "--run", "--yes", code=2)
    assert standing_in.requests == []
    # The same row, as Ollama writes it, is read.
    standing_in.httpd.respond = lambda path: (200, {}, _with())
    (model,) = said(capsys, str(paper), "--providers")["models"]
    assert model["goes"] == "this-machine"


def test_the_question_has_a_limit_of_time_whatever_answers(
    paper: Path, standing_in: Ollama, monkeypatch, capsys
) -> None:
    """A program that sends its answer a byte at a time keeps each read within the limit, and
    the question ends all the same. It reads no clock: the command comes back while the answer
    is still being sent, however slow the machine. The answer ends by itself after a minute, so
    that a question with no limit fails here and does not hang."""
    monkeypatch.setattr(ollama, "PATIENCE", 0.5)
    pieces = 600
    let_go, sent_whole = threading.Event(), threading.Event()

    def drip(self) -> None:
        self.send_response(200)
        self.send_header("Content-Length", str(pieces))
        self.end_headers()
        for _ in range(pieces - 1):
            if let_go.wait(0.1):
                return
            self.wfile.write(b" ")
        sent_whole.set()
        self.wfile.write(b" ")

    monkeypatch.setattr(_StandIn, "do_GET", drip)
    configure(paper, HERE)
    try:
        out, _err = printed(capsys, str(paper), "--providers")
        assert not sent_whole.is_set(), "the question waited for the whole answer"
    finally:
        let_go.set()
    assert "Ollama did not answer" in out


def test_an_ollama_that_is_there_and_slow_is_waited_for() -> None:
    """A real one took 31.5 seconds to say what a model holds, whose file nothing had opened that
    day, and more than three for its list on a busy computer (2027-01-02). Cut off after five, it
    was said not to answer, and the second try went well."""
    assert ollama.PATIENCE >= 60


# --------------------------------------------------------------------- what is asked, and whom


def test_the_question_is_one_and_holds_nothing_of_the_paper(
    paper: Path, standing_in: Ollama, monkeypatch, capsys
) -> None:
    # A proxy on another computer is not asked: nothing listens at this one.
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    configure(paper, COPY, HERE)
    for argv in (["--providers"], ["--run", "--dry-run"], ["--run", "--yes"]):
        standing_in.httpd.seen.clear()
        printed(capsys, str(paper), *argv)
        [(method, path, headers, body)] = standing_in.questions
        assert (method, path, body) == ("GET", "/api/tags", b"")
        assert "mine" not in str(headers) and "model-l" not in str(headers)
        assert headers["User-Agent"].startswith("manuscript-guard/")


@pytest.mark.parametrize(
    "models",
    [
        ["openai/model-a"],
        ["ollama/gpt-oss:120b-cloud", "ollama/gemma4:cloud"],
        ["lab/mine"],
    ],
    ids=["no model of Ollama's", "names that say it", "a server the paper adds"],
)
def test_ollama_is_asked_only_of_its_own_models_whose_names_do_not_say(
    paper: Path, standing_in: Ollama, capsys, models: list[str]
) -> None:
    """And no other address is: a server the paper adds may be anybody's."""
    for lab in _listening():
        configure(paper, *models)
        settings = paper / "paper.yaml"
        settings.write_text(settings.read_text(encoding="utf-8")
                            + f"  providers:\n    lab: {{base_url: '{lab.url}/v1'}}\n",
                            encoding="utf-8")  # fmt: skip
        restrict(paper)
        printed(capsys, str(paper), "--providers")
        printed(capsys, str(paper), "--run", "--dry-run")
        printed(capsys, str(paper), "--run", "--yes", code=2)
        assert standing_in.httpd.seen == [] and lab.httpd.seen == []


def test_no_command_but_the_panel_s_asks_ollama(
    paper: Path, standing_in: Ollama, capsys
) -> None:
    """`sign` asks where the custodian restricts sending, since what is signed is where it goes;
    `check` never does, or it would say one thing here and another on the next computer."""
    configure(paper, COPY)
    main(["check", str(paper)])
    main(["review", str(paper)])
    main(["sign", str(paper), "--as", "Nobody", "--finding", "x"])
    restrict(paper)
    main(["check", str(paper)])
    assert standing_in.httpd.seen == []


@pytest.mark.parametrize(
    "written, listed",
    [
        ("mine", "mine:latest"),
        ("mine:latest", "mine:latest"),
        ("Mine", "mine:latest"),
        ("mine:8b", "Mine:8B"),
        ("library/mine", "mine:latest"),
        ("registry.ollama.ai/library/mine:latest", "mine:latest"),
        ("someone/mine", "someone/mine:latest"),
        ("hf.co/someone/mine:Q4_K_M", "hf.co/someone/mine:Q4_K_M"),
        ("mine:8b:local", "mine:8b"),
    ],
)
def test_a_model_is_known_by_every_name_ollama_takes_for_it(
    standing_in: Ollama, written: str, listed: str
) -> None:
    asked = providers.configured_models({"review": {"models": [f"ollama/{written}"]}})
    standing_in.models = [{"name": listed, "model": listed, **ELSEWHERE}]
    (model,) = ollama.located(asked)
    assert providers.passed_to(model) == "ollama.com"
    standing_in.models = [{"name": listed, "model": listed}]
    (model,) = ollama.located(asked)
    assert not providers.passed_on(model) and providers.untold(model) is None


@pytest.mark.parametrize("listed", ["mine:8b", "someone/mine:latest", "hf.co/library/mine:latest"])
def test_another_model_s_row_is_not_taken_for_this_one_s(
    standing_in: Ollama, listed: str
) -> None:
    standing_in.models = [{"name": listed, "model": listed}]
    asked = providers.configured_models({"review": {"models": [COPY]}})
    (model,) = ollama.located(asked)
    assert providers.untold(model) == ollama.NOT_LISTED


@pytest.mark.parametrize("last", [{}, ELSEWHERE], ids=["last here", "last elsewhere"])
def test_of_two_rows_of_one_name_the_one_that_leaves_is_believed(
    standing_in: Ollama, last: dict
) -> None:
    first = {} if last else ELSEWHERE
    standing_in.models = [{"name": "mine:latest", **first}, {"name": "Mine:latest", **last}]
    asked = providers.configured_models({"review": {"models": [COPY]}})
    assert providers.passed_on(ollama.located(asked)[0])


# --------------------------------------------------------------------- what was agreed to


def test_a_yes_to_a_model_that_stayed_is_no_yes_to_one_that_leaves(
    paper: Path, standing_in: Ollama, capsys
) -> None:
    """The same request to the same address, but the name stands for another model since."""
    configure(paper, HERE)
    agreed = said(capsys, str(paper), "--run", "--dry-run")["fingerprint"]
    standing_in.models = [{"name": "model-l:latest", **ELSEWHERE}]
    _out, err = printed(capsys, str(paper), "--run", "--yes", "--agreed", agreed, code=2)
    assert "not what was agreed to" in " ".join(err.split()) and standing_in.requests == []

    standing_in.models = LISTED
    printed(capsys, str(paper), "--run", "--yes", "--agreed", agreed)
    assert len(standing_in.requests) == 4


# --------------------------------------------------------------------- a server not Ollama's


def test_a_model_passed_to_a_server_that_is_not_ollama_s_is_said_to_go_there(
    paper: Path, standing_in: Ollama, monkeypatch, capsys
) -> None:
    """Ollama passes a model on to any host that its OLLAMA_REMOTES allows. That host is named,
    and nothing is known of its terms: Ollama's own are not given for them."""
    configure(paper, COPY)
    restrict(paper)
    assert authorise(paper) == 0, "the custodian authorises Ollama's own servers"
    standing_in.models = [{"name": "mine:latest", "remote_model": "m",
                           "remote_host": "https://gpu.lab.example:443"}]  # fmt: skip
    (model,) = said(capsys, str(paper), "--providers")["models"]
    assert (model["goes"], model["terms"]) == ("passed-on", None)
    assert model["where"] == "leaves this machine through gpu.lab.example"
    out, _err = printed(capsys, str(paper), "--run", "--dry-run")
    assert "Terms of gpu.lab.example: none are recorded here" in out and "Ollama cloud" not in out
    (to,) = said(capsys, str(paper), "--run", "--dry-run")["to"]
    assert to["terms"] is None and "Ollama's servers" not in to["where"]
    assert "all 4 leave this machine through gpu.lab.example (mine)" in to["where"]

    _out, err = printed(capsys, str(paper), "--run", "--yes", code=2)
    assert "changed since" in err and standing_in.requests == [], "and to no other server"
    assert authorise(paper) == 0
    asked: list[str] = []
    monkeypatch.setattr(commands, "interactive", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt="": asked.append(prompt) or "no")
    printed(capsys, str(paper), "--run", code=2)
    assert "and on to gpu.lab.example?" in asked[0] and "Ollama's servers" not in asked[0]


def test_the_custodian_can_say_yes_to_whom_it_is_passed_to_with_ollama_off(
    paper: Path, standing_in: Ollama, capsys
) -> None:
    """What they authorise is the most that may happen: that it goes on to Ollama's servers."""
    configure(paper, COPY)
    restrict(paper)
    (signable,) = custodian.send_signables(load_project(paper)[0])
    standing_in.models = []
    (untold,) = custodian.send_signables(load_project(paper)[0])
    assert untold.digest == signable.digest
    assert "may pass it on to Ollama's servers" in untold.findings[0].message
