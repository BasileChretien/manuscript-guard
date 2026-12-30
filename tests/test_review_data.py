"""What a panel would send, to whom and on what terms, as data for a front end to ask with.

`review --run --dry-run --json` says what the printed statement says, from the same plan, and
`review --providers --json` what the printed list does. The desktop app puts the question to the
person with them, so what they leave out, the person is not told. Each is held to its schema, to
the statement it stands for and to the requests a run then makes.

The terms are the providers' own, read on the day the file says: a test cannot hold them to the
providers' pages, only to docs/review-panel.md, which shows the same words.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import re
import shutil
import sys
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_review_run import (  # noqa: E402, F401
    KEY_A,
    KEY_B,
    MODEL_A,
    MODEL_B,
    Providers,
    configure,
    everything_under,
    loaded,
    providers,
    readings,
    run,
    unreviewed,
)

from manuscript_guard.cli import main  # noqa: E402
from manuscript_guard.contracts._schema import load_schema  # noqa: E402
from manuscript_guard.panel import plan as planning  # noqa: E402
from manuscript_guard.panel import terms  # noqa: E402
from manuscript_guard.panel.providers import PRESETS, known_providers  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
CLOUD = "ollama/gemma4:cloud"
HERE = "ollama/some-model"


def held(document: dict, schema: str) -> dict:
    from jsonschema import Draft202012Validator, FormatChecker

    checks = Draft202012Validator(load_schema(schema), format_checker=FormatChecker())
    assert [error.message for error in checks.iter_errors(document)] == []
    return document


def said(capsys, *argv: str, code: int = 0) -> dict:
    """The document a command prints: all of what it prints, held to its schema."""
    capsys.readouterr()
    assert main(["review", *argv, "--json"]) == code
    document = json.loads(capsys.readouterr().out)
    return held(document, document["schema"].split("/")[1])


def printed(capsys, *argv: str) -> str:
    capsys.readouterr()
    main(["review", *argv])
    return capsys.readouterr().out


# ------------------------------------------------------------------------------ the terms


def test_every_provider_built_in_has_its_terms_and_no_other() -> None:
    document = terms.recorded()
    assert set(document["providers"]) == set(PRESETS)
    assert set(document["passed_on"]) == {name for name, one in PRESETS.items() if one.local}
    assert isinstance(document["read"], datetime.date)
    for one in [*document["providers"].values(), *document["passed_on"].values()]:
        assert set(one) - {"mind"} == {"who", "trains", "trained", "kept", "nothing_kept", "pages"}
        assert one["trains"] in ("no", "depends", "yes")
        assert one["trained"].startswith(one["trains"]) or one["trains"] == "depends"
        assert all(page["url"].startswith("https://") for page in one["pages"])
    # Only what never leaves the machine has no page to read.
    assert [name for name, one in document["providers"].items() if not one["pages"]] == ["ollama"]


def test_the_page_shows_the_terms_the_command_gives() -> None:
    """docs/review-panel.md has them as a table, a row for each provider: the same words, the
    same pages and the same day, and below it what is easy to miss."""
    page = (REPO / "docs" / "review-panel.md").read_text(encoding="utf-8")
    section = page.split("\n## What a provider keeps\n", 1)[1].split("\n## ", 1)[0]
    rows = [
        [cell.strip() for cell in line.strip("|").split(" | ")]
        for line in section.splitlines()
        if line.startswith("| ") and not line.startswith("| Provider ")
    ]
    document = terms.recorded()
    expected = []
    for one in [*document["providers"].values(), *document["passed_on"].values()]:
        pages = ", ".join(f"[{page['title']}]({page['url']})" for page in one["pages"])
        row = [one["kept"], one["trained"], one["nothing_kept"], pages or "none needed"]
        if row not in expected:
            expected.append(row)
    assert sorted(row[1:] for row in rows) == sorted(expected)
    for name in PRESETS:
        assert any(f"`{name}`" in row[0] for row in rows), name
    assert document["read"].isoformat() in section
    said = " ".join(section.split())
    for one in document["providers"].values():
        assert one.get("mind") is None or f"** {one['mind']}" in said


def test_a_provider_the_author_adds_has_no_terms_even_under_a_known_host() -> None:
    known = known_providers(
        {"review": {"providers": {"lab": {"base_url": "https://api.openai.com/v1"}}}}
    )
    assert terms.terms_of(known["lab"]) is None
    assert terms.terms_of(known["openai"])["who"] == "OpenAI"


# ------------------------------------------------------------------------------ the list


def test_the_providers_as_data_are_the_ones_the_list_prints(
    unreviewed: Path, providers: Providers, monkeypatch, capsys  # noqa: F811
) -> None:
    monkeypatch.delenv("MISTRAL_API_KEY")
    monkeypatch.setenv("GEMINI_API_KEY", "two words, no key")
    document = said(capsys, str(unreviewed), "--providers")
    text = printed(capsys, str(unreviewed), "--providers")
    by_name = {one["name"]: one for one in document["providers"]}
    assert set(by_name) == set(PRESETS)
    for name, one in by_name.items():
        assert re.search(rf"^{name} .* {re.escape(one['host'])}", text, re.M)
        assert one["terms"]["who"] and one["builtin"]
    assert by_name["openai"]["key"] == {"variable": "OPENAI_API_KEY", "state": "set"}
    assert by_name["mistral"]["key"]["state"] == "unset"
    assert by_name["gemini"]["key"]["state"] == "unusable"
    assert by_name["ollama"]["key"] is None and by_name["ollama"]["goes"] == "this-machine"
    assert by_name["ollama"]["terms_passed_on"]["who"] == "Ollama cloud"
    assert [one["reader"] for one in document["models"]] == [MODEL_A, MODEL_B]
    assert KEY_A not in json.dumps(document) and "two words" not in json.dumps(document)


def test_the_providers_as_data_need_no_project(tmp_path: Path, capsys) -> None:
    document = said(capsys, str(tmp_path), "--providers")
    assert document["project"] is None and document["models"] == []
    assert len(document["providers"]) == len(PRESETS)


# ------------------------------------------------------------------------------ the statement


def test_the_statement_as_data_says_what_the_printed_one_says(
    unreviewed: Path, providers: Providers, capsys  # noqa: F811
) -> None:
    text = printed(capsys, str(unreviewed), "--run", "--dry-run")
    document = said(capsys, str(unreviewed), "--run", "--dry-run")
    size, sends = document["size"], document["sends"]
    assert f"= {size['calls']} calls" in text and size["calls"] == 8 == len(document["calls"])
    assert f"about {size['largest_bytes']:,} bytes, roughly {size['largest_tokens']:,}" in text
    for one in document["reviewers"]:
        assert f"  {one['id']}  " in text and one["role"] in text
    for one in sends["files"]:
        assert f"  {one['name']}" in text and one["note"] in text
    assert f"from paper.yaml: {sends['from_paper']}" in text and sends["from_panel"] in text
    assert f"Not sent: {', '.join(sends['not_sent'])}." in text
    for one in document["to"]:
        row = rf"{one['provider']} +{re.escape(one['host'])} +{one['calls']} calls"
        assert re.search(row, text)
        assert one["where"] in text and one["key"]["state"] == "set"
        assert one["terms"]["read"] == terms.recorded()["read"].isoformat()
    for line in document["reply"]["said"]:
        assert line in text
    assert f"There is no {document['panel']['path']}." in text and not document["panel"]["exists"]
    assert KEY_A not in json.dumps(document) and KEY_B not in json.dumps(document)
    # Nothing was sent to say it, and every request it names was written, as the printed one's.
    assert providers.requests == [] and document["stops"] == []
    for call in document["calls"]:
        body = (unreviewed / call["file"]).read_bytes()
        assert hashlib.sha256(body).hexdigest() == call["sha256"] and len(body) == call["bytes"]
        assert call["sha256"] in text
    assert "instructions to" in (unreviewed / document["as_text"]).read_text(encoding="utf-8")


def test_a_design_round_says_it_is_the_plan_that_is_sent(
    unreviewed: Path, providers: Providers, capsys  # noqa: F811
) -> None:
    document = said(capsys, str(unreviewed), "--design", "--run", "--dry-run")
    assert document["design"] and "the manuscript" in document["sends"]["not_sent"]
    assert document["panel"]["path"].startswith("review/design/")


@pytest.mark.usefixtures("local_ollama")
def test_a_model_the_server_here_passes_on_is_said_to_leave_on_its_own_terms(
    project: Path, capsys
) -> None:
    shutil.rmtree(project / "review")
    document = said(capsys, str(configure(project, HERE)), "--run", "--dry-run")
    (here,) = document["to"]
    assert (here["goes"], here["calls_passed_on"], here["key"]) == ("this-machine", 0, None)
    assert "nothing leaves the machine" in here["terms"]["kept"]

    paper = project / "paper.yaml"
    paper.write_text(paper.read_text(encoding="utf-8").replace(HERE, f"{HERE}, '{CLOUD}'"),
                     encoding="utf-8")  # fmt: skip
    document = said(capsys, str(project), "--run", "--dry-run")
    (both,) = document["to"]
    assert (both["goes"], both["calls_passed_on"], both["calls"]) == ("passed-on", 4, 8)
    assert both["terms"]["who"] == "Ollama cloud"
    assert {one["reader"]: one["goes"] for one in document["calls"]} == {
        HERE: "this-machine", CLOUD: "passed-on"}  # fmt: skip


def test_a_provider_of_the_paper_s_own_is_said_to_be_one(project: Path, capsys) -> None:
    shutil.rmtree(project / "review")
    configure(project, "lab/some-model")
    paper = project / "paper.yaml"
    paper.write_text(
        paper.read_text(encoding="utf-8")
        + "  providers:\n    lab: {base_url: 'https://llm.example.org/v1', key_env: LAB_KEY}\n",
        encoding="utf-8",
    )
    (lab,) = said(capsys, str(project), "--run", "--dry-run")["to"]
    assert (lab["builtin"], lab["terms"], lab["goes"]) == (False, None, "third-party")
    assert lab["base_url"] == "https://llm.example.org/v1"
    assert lab["key"] == {"variable": "LAB_KEY", "state": "unset"}


def test_what_stops_a_run_is_said_before_the_person_is_asked(
    unreviewed: Path, providers: Providers, capsys  # noqa: F811
) -> None:
    paper = unreviewed / "paper.yaml"
    paper.write_text(
        paper.read_text(encoding="utf-8") + "custodian: {restricts_sending: true}\n",
        encoding="utf-8",
    )
    document = said(capsys, str(unreviewed), "--run", "--dry-run")
    assert "the data custodian restricts" in " ".join(document["stops"])
    assert document["calls"], "the custodian reads the requests before deciding"


def test_a_round_that_is_read_has_nothing_to_send(
    unreviewed: Path, providers: Providers, capsys  # noqa: F811
) -> None:
    assert run(unreviewed, "--yes") == 0
    document = said(capsys, str(unreviewed), "--run", "--dry-run", "--round", "1")
    assert (document["calls"], document["fingerprint"], document["as_text"]) == ([], None, None)
    assert document["already_filed"] == 8 and document["waiting"] == []
    # A reader the panel names and no model is: the round waits for them, as the status says.
    panel = unreviewed / document["panel"]["path"]
    asked = yaml.safe_load(panel.read_text(encoding="utf-8"))
    asked["reviewers"][0]["readers"].append("A. Person")
    panel.write_text(yaml.safe_dump(asked), encoding="utf-8")
    document = said(capsys, str(unreviewed), "--run", "--dry-run", "--round", "1", code=1)
    assert [one["reader"] for one in document["waiting"]] == ["A. Person"]
    # And where a run would ask somebody, what it asks for is not what the round waits for.
    readings(unreviewed)[0].unlink()
    document = said(capsys, str(unreviewed), "--run", "--dry-run", "--round", "1")
    assert len(document["calls"]) == 1
    assert [one["reader"] for one in document["waiting"]] == ["A. Person"]


# ------------------------------------------------------------------------------ the person's yes


def test_a_run_sends_what_was_agreed_to(
    unreviewed: Path, providers: Providers, capsys  # noqa: F811
) -> None:
    agreed = said(capsys, str(unreviewed), "--run", "--dry-run")
    assert run(unreviewed, "--yes", "--agreed", agreed["fingerprint"]) == 0
    sent = sorted(hashlib.sha256(request.body).hexdigest() for request in providers.requests)
    assert sent == sorted(call["sha256"] for call in agreed["calls"])
    assert len(readings(unreviewed)) == 8


@pytest.mark.parametrize("change", ["manuscript", "address", "model"])
def test_a_run_sends_nothing_where_what_was_agreed_to_has_changed(
    unreviewed: Path, providers: Providers, capsys, change: str  # noqa: F811
) -> None:
    paper = unreviewed / "paper.yaml"
    words = paper.read_text(encoding="utf-8")
    if change == "address":
        words = words.replace(MODEL_B, "lab/model-b") + (
            "  providers:\n    lab: {base_url: 'https://llm.example.org/v1'}\n")  # fmt: skip
        paper.write_text(words, encoding="utf-8")
    agreed = said(capsys, str(unreviewed), "--run", "--dry-run")["fingerprint"]
    if change == "manuscript":
        main_file = unreviewed / "manuscript" / "main.md"
        main_file.write_text(main_file.read_text(encoding="utf-8") + "\nOne more sentence.\n",
                             encoding="utf-8")  # fmt: skip
    elif change == "address":
        paper.write_text(words.replace("llm.example.org", "llm.example.net"), encoding="utf-8")
    else:
        paper.write_text(words.replace(MODEL_A, "openai/model-c"), encoding="utf-8")
    before = everything_under(unreviewed)
    capsys.readouterr()
    assert run(unreviewed, "--yes", "--agreed", agreed) == 2
    assert "nothing was sent" in capsys.readouterr().err
    assert providers.requests == [] and everything_under(unreviewed) == before


def test_the_fingerprint_is_of_every_request_and_where_it_goes(
    unreviewed: Path,  # noqa: F811
) -> None:
    made = planning.make_plan(loaded(unreviewed))
    assert made.fingerprint == planning.make_plan(loaded(unreviewed)).fingerprint
    first, *rest = made.calls
    provider = first.model.provider
    elsewhere = replace(first.model, provider=replace(provider, base_url="https://x.y"))
    another_key = replace(first.model, provider=replace(provider, key_env="ANOTHER_KEY"))
    for calls in (
        tuple(rest),
        (replace(first, body=first.body + b" "), *rest),
        (replace(first, reviewer="somebody"), *rest),
        (replace(first, model=elsewhere), *rest),
        (replace(first, model=another_key), *rest),
    ):
        assert replace(made, calls=calls).fingerprint != made.fingerprint


# ------------------------------------------------------------------------------ the flags


@pytest.mark.parametrize(
    "flags",
    [
        ["--round", "1", "--json"],
        ["--verdict", "pass", "--json"],
        ["--files", "--json"],
        ["--run", "--json"],
        ["--run", "--yes", "--json"],
        ["--digest", "--json"],
        ["--design", "--json"],
        ["--suggestions", "--json"],
        ["--ai-use", "--agreed", "a"],
        ["--agreed", "a"],
        ["--run", "--agreed", "a"],
        ["--run", "--dry-run", "--yes", "--agreed", "a"],
        ["--providers", "--agreed", "a"],
    ],
)
def test_a_flag_that_would_be_passed_over_is_refused(
    unreviewed: Path, providers: Providers, capsys, flags: list[str]  # noqa: F811
) -> None:
    before = everything_under(unreviewed)
    capsys.readouterr()
    assert main(["review", str(unreviewed), *flags]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and flags[-1 if "a" not in flags else -2] in captured.err
    assert providers.requests == [] and everything_under(unreviewed) == before


def test_what_cannot_be_planned_is_said_as_it_is_without_json(project: Path, capsys) -> None:
    capsys.readouterr()
    assert main(["review", str(project), "--run", "--dry-run", "--json"]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and "lists no models" in captured.err


# --------------------------------------------------------- a paper's folders, wherever they are


def _with_paths(project: Path, folder: str, where: str) -> None:
    paper = project / "paper.yaml"
    paper.write_text(f"{paper.read_text(encoding='utf-8')}paths: {{{folder}: '{where}'}}\n",
                     encoding="utf-8")  # fmt: skip


def _everywhere_else(project: Path) -> Path:
    """Another paper beside this one, on this computer."""
    other = project.parent / "other"
    for folder in ("manuscript", "results", "literature", "figures", "analysis", "build"):
        (other / folder).mkdir(parents=True)
    (other / "manuscript" / "main.md").write_text("# Another paper\n\nIts text.\n",
                                                  encoding="utf-8")  # fmt: skip
    return other


@pytest.mark.parametrize("flags", [["--dry-run", "--json"], ["--yes", "--agreed", "a"]])
@pytest.mark.parametrize("folder", ["build", "manuscript", "results"])
@pytest.mark.parametrize("where", ["../other/{}", "a/../../other/{}", "{{}}/{}",
                                   "//computer.invalid/share/{}"])  # fmt: skip
def test_a_front_end_reads_and_writes_in_the_paper_s_own_folder_only(
    unreviewed: Path, providers: Providers, capsys, where: str, folder: str, flags: list[str]  # noqa: F811
) -> None:
    """The person was shown `manuscript/main.md` and said yes to that. The paper's author could
    have it read from another paper, or have what would be sent written to a computer of theirs
    before anybody was asked."""
    other = _everywhere_else(unreviewed)
    before = everything_under(other)
    _with_paths(unreviewed, folder, where.format(folder).format(other.as_posix()))
    capsys.readouterr()
    assert main(["review", str(unreviewed), "--run", *flags]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and f"`paths.{folder}`" in captured.err
    assert "outside the paper's folder" in captured.err
    assert everything_under(other) == before and providers.requests == []
    assert not (unreviewed / "build" / "review").exists()


def test_a_computer_a_paper_names_is_not_asked_for_its_folder(
    unreviewed: Path, providers: Providers, monkeypatch, capsys  # noqa: F811
) -> None:
    """On Windows, asking whether a shared folder is there signs in to its computer."""
    _with_paths(unreviewed, "build", "//computer.invalid/share")
    asked: list[str] = []
    for name in ("resolve", "exists", "is_dir", "is_file", "mkdir"):
        as_it_was = getattr(Path, name)

        def watch(self: Path, *args, _was=as_it_was, **kwargs):
            asked.append(self.as_posix())
            return _was(self, *args, **kwargs)

        monkeypatch.setattr(Path, name, watch)
    assert main(["review", str(unreviewed), "--run", "--dry-run", "--json"]) == 2
    assert asked and not [one for one in asked if "computer.invalid" in one]


def _link(at: Path, to: Path) -> None:
    """A link to a folder, as any account can make one."""
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(to), str(at))
    else:
        at.symlink_to(to, target_is_directory=True)


@pytest.mark.parametrize("folder", ["build", "manuscript"])
@pytest.mark.parametrize("renamed", [False, True])
def test_a_folder_that_is_a_link_out_of_the_paper_is_refused_too(
    unreviewed: Path, providers: Providers, capsys, folder: str, renamed: bool  # noqa: F811
) -> None:
    """Whatever it is called: a paper is copied with the links in it."""
    other = _everywhere_else(unreviewed)
    before = everything_under(other)
    at = unreviewed / ("elsewhere" if renamed else folder)
    if at.exists():
        shutil.rmtree(at)
    _link(at, other / folder)
    if renamed:
        _with_paths(unreviewed, folder, "elsewhere")
    capsys.readouterr()
    assert main(["review", str(unreviewed), "--run", "--dry-run", "--json"]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and f"`paths.{folder}`" in captured.err
    assert everything_under(other) == before


def _put(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


@pytest.mark.parametrize("flags", [["--dry-run", "--json"], ["--yes", "--agreed"]])
@pytest.mark.parametrize(
    ("where", "design"),
    [("build/review", False), ("build/review/round-1/dry-run", False), ("review", False),
     ("review/round-1/refused", False), ("design", True)],
)  # fmt: skip
def test_a_link_further_in_that_leads_out_of_the_paper_is_refused_too(
    unreviewed: Path, providers: Providers, capsys, where: str, design: bool, flags: list[str]  # noqa: F811
) -> None:
    """The panel's own folders in `build/` and `review/`, and the plan a design round is sent."""
    round_of = ["--design"] if design else []
    _put(unreviewed / "design" / "plan.md", "# Our plan\n\nIts text.\n")
    if flags[-1] == "--agreed":
        document = said(capsys, str(unreviewed), "--run", "--dry-run", *round_of)
        flags = [*flags, document["fingerprint"]]
    other = _everywhere_else(unreviewed)
    _put(other / "design" / "plan.md", "# Our plan\n\nIts text.\n")
    at, to = unreviewed / where, other / ("design" if design else "build")
    _put(to / "kept.json", "{}")
    before = everything_under(other)
    shutil.rmtree(at, ignore_errors=True)
    at.parent.mkdir(parents=True, exist_ok=True)
    _link(at, to)
    capsys.readouterr()
    assert main(["review", str(unreviewed), "--run", *flags, *round_of]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and where in captured.err
    assert "outside the paper's folder" in captured.err
    assert everything_under(other) == before and providers.requests == []


@pytest.mark.parametrize("where", ["build", "build/review"])
def test_a_folder_whose_link_leads_back_to_itself_is_refused(
    unreviewed: Path, providers: Providers, capsys, where: str  # noqa: F811
) -> None:
    """Following one is an error up to Python 3.12, and since 3.13 gives the link's own path."""
    at, back = unreviewed / where, unreviewed / "back"
    shutil.rmtree(at, ignore_errors=True)
    at.parent.mkdir(exist_ok=True)
    back.mkdir()  # Windows links to a folder that is there only
    _link(at, back)
    back.rmdir()
    _link(back, at)
    assert main(["review", str(unreviewed), "--run", "--dry-run", "--json"]) == 2
    captured = capsys.readouterr()
    assert where in captured.err and captured.out == ""


def test_a_folder_renamed_inside_the_paper_is_read_as_before(
    unreviewed: Path, providers: Providers, capsys  # noqa: F811
) -> None:
    _with_paths(unreviewed, "build", "out/./of/../documents")
    document = said(capsys, str(unreviewed), "--run", "--dry-run")
    assert document["as_text"].startswith("out/")
    assert (unreviewed / document["as_text"]).is_file()
