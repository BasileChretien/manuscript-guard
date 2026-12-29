"""`read code --to provider/model`: the analysis code where the data's custodian restricts sending.

`read code` gives none then, since nothing says to which provider an agent sends it. The app's
assistant knows, and the custodian can sign for that one alone (`send-code-to/<provider>`).
"""

from __future__ import annotations

import json
import sys
import threading
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_assistant_agreement import (  # noqa: E402
    NO_CODE,
    OPENAI,
    asked,
    kept_words,
    restrict,
    settings,
    signs,
)

from manuscript_guard import cli  # noqa: E402
from manuscript_guard.agent_tools.tools import TOOLS, not_taken  # noqa: E402
from manuscript_guard.contracts import load_project  # noqa: E402
from manuscript_guard.panel.assistant.custodian import assistant_signables  # noqa: E402
from manuscript_guard.panel.providers import known_providers  # noqa: E402
from manuscript_guard.sign_offs import digest_of, holder, sign  # noqa: E402

SCRIPT = "analysis/01_disproportionality.py"
FOR_THE_PAPER, FOR_THE_CODE = ("G11/custodian/send-to/openai", "G11/custodian/send-code-to/openai")


def read(capsys: Any, root: Path, what: str, *line: str) -> tuple[int, Any, str]:
    exit_code = cli.main(["read", what, str(root), *line, "--json"])
    said = capsys.readouterr()
    return exit_code, json.loads(said.out) if said.out else None, said.err


def test_the_code_goes_to_the_provider_the_custodian_signed_for(project: Path, capsys) -> None:
    restrict(project)
    # The yes for the paper is none for the code.
    for finding in (None, FOR_THE_PAPER):
        assert finding is None or signs(project, finding)
        exit_code, given, said = read(capsys, project, "code", "--to", OPENAI)
        assert exit_code == 2 and given is None and FOR_THE_CODE in said
    assert signs(project, FOR_THE_CODE)
    assert SCRIPT in read(capsys, project, "code", "--to", OPENAI)[1]["scripts"]
    given = read(capsys, project, "code", "--to", OPENAI, "--file", SCRIPT)[1]
    assert "import" in given["text"]


def test_a_signature_from_before_the_figures_scripts_were_given_is_asked_for_again(
    project: Path, capsys
) -> None:
    """It was for "the analysis code" and no more, and `figures/forest.py` went out on it (the
    round of #1333)."""
    restrict(project)
    assert signs(project, FOR_THE_PAPER)
    loaded, _ = load_project(project)
    [now] = assistant_signables(loaded, FOR_THE_CODE)
    address = known_providers(loaded.paper)["openai"].base_url
    before = digest_of("send-code-to", "openai", address, False)
    sign(loaded, replace(now, digest=before), holder(loaded, "data_custodian"))
    for line in ((), ("--file", "figures/forest.py"), ("--file", SCRIPT)):
        exit_code, given, said = read(capsys, project, "code", "--to", OPENAI, *line)
        assert exit_code == 2 and given is None, line
        assert "the signature did not take its figures' scripts" in said and FOR_THE_CODE in said
    # What they signed for the paper stands.
    assert asked(project).kinds == NO_CODE and asked(project).stops == ()
    assert signs(project, FOR_THE_CODE)
    assert any("with the scripts that draw the figures" in one for one in kept_words(project))
    given = read(capsys, project, "code", "--to", OPENAI, "--file", "figures/forest.py")[1]
    assert "import" in given["text"]


def test_a_signature_for_one_provider_opens_the_code_to_no_other(project: Path, capsys) -> None:
    restrict(project)
    assert signs(project, FOR_THE_PAPER) and signs(project, FOR_THE_CODE)
    exit_code, given, said = read(capsys, project, "code", "--to", "anthropic/some-model")
    assert exit_code == 2 and given is None and "send-code-to/anthropic" in said
    # Where nothing says to whom it goes, it goes to nobody, whoever was signed for.
    exit_code, given, said = read(capsys, project, "code")
    assert exit_code == 2 and given is None and "restricts" in said


def test_a_rule_that_cannot_be_read_gives_no_code(project: Path, capsys) -> None:
    """Whatever is written there but a plain no is taken for a yes, as without `--to`."""
    settings(project, custodian={"restricts_sending": "yes"})
    exit_code, given, said = read(capsys, project, "code", "--to", OPENAI)
    assert exit_code == 2 and given is None and "custodian" in said


def test_where_nobody_restricts_sending_it_is_read_as_without(project: Path, capsys) -> None:
    assert read(capsys, project, "code", "--to", OPENAI) == read(capsys, project, "code")


@pytest.mark.parametrize(("line", "says"), [
    (("text", "--to", OPENAI), "text takes no --to"),
    (("code", "--to", "nobody/x"), "no provider called 'nobody'"),
    (("code", "--to", "x"), "is not provider/model"),
])  # fmt: skip
def test_a_model_that_cannot_be_read_is_said(
    project: Path, capsys, line: tuple[str, ...], says: str
) -> None:
    restrict(project)
    exit_code, given, said = read(capsys, project, *line)
    assert exit_code == 2 and given is None and says in said


def test_an_agent_cannot_say_which_model_it_is() -> None:
    """`mcp` gives the tool without it: an agent that named the model it is would open the code to
    itself. The app names the model, which is the one it asks."""
    assert "to" not in TOOLS["read_code"].takes
    assert not_taken(TOOLS["read_code"], {"to": OPENAI}) == "read_code takes no to"


def test_the_assistant_names_the_model_that_it_asks(project: Path) -> None:
    pytest.importorskip("pygls")
    from test_assistant_tools import a_loop

    from manuscript_guard.serve.assistant_tools import Runner

    restrict(project)
    with a_loop() as loop:
        refused = Runner(project, loop, OPENAI)("read_code", {}, frozenset({"code"}),
                                                threading.Event())  # fmt: skip
        assert refused.failed and FOR_THE_CODE in refused.text
        assert signs(project, FOR_THE_CODE)
        given = Runner(project, loop, OPENAI)("read_code", {}, frozenset({"code"}),
                                              threading.Event())  # fmt: skip
        assert not given.failed and SCRIPT in given.text
