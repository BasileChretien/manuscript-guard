"""`journal --propose`: a model reads the journal's stored pages for one type of article, and what
it says is kept for a person to confirm.

What can go wrong is that something of the paper leaves with the page, that it leaves without the
person's yes, or that what a model made up is given as the journal's rule. No test here opens a
connection: the transport is replaced by one that answers from what each test sets up, and that
records what it was sent."""

from __future__ import annotations

import json
import shutil
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml

from manuscript_guard import ai_use_told, journal_proposals, statement
from manuscript_guard.cli import main
from manuscript_guard.contracts import load_project
from manuscript_guard.contracts._schema import load_schema, read_structured, validate
from manuscript_guard.gates import ai_use
from manuscript_guard.journal_proposals import NoProposal, hold
from manuscript_guard.journal_rules import ASKED, pages_digest
from manuscript_guard.panel import client, commands, journal, providers
from manuscript_guard.panel.client import HttpResponse, TransportError

EXAMPLE = Path(__file__).resolve().parent.parent / "example"
JOURNALS = Path("profiles") / "journals"
PROFILE, PAGE = JOURNALS / "a-journal.yaml", JOURNALS / "sources" / "a-journal.txt"
READINGS = JOURNALS / "readings" / "a-journal"
KEY = "sk-test-openai-0123456789SECRETA"
MODEL, TYPE, WHO, TODAY = "openai/model-a", "Short report", "Ada Example", "2027-01-09"
#: A word that no page, no instruction and no provider has: it stands for the paper.
OF_THE_PAPER = "zygomorphite"
SAYS = """Instructions for authors

Original article
The abstract has no more than 300 words, and the main text no more than 3,500 words.
Short report
The abstract has no more than 150 words, under the headings Purpose and Outcome.
The main text has no more than 1,500 words and no more than two tables.
Every article needs a statement of who paid for the work, headed Funding.
State the competing interests of each author.
Send the main document as a Word file.
Cite in the Vancouver style, with numbered references.
Enclose a letter of no more than one page to the editor.
"""
ABSTRACT = {"rule": "limits.abstract_words", "values": ["150"],
            "quote": "The abstract has no more than 150 words"}  # fmt: skip
TABLES = {"rule": "limits.tables", "values": ["2"], "quote": "no more than two tables"}
LETTER = {"rule": "manual", "values": ["a letter of one page at the most"],
          "quote": "Enclose a letter of no more than one page to the editor."}  # fmt: skip
FUNDING = {"rule": "required_statements.funding", "values": [],
           "quote": "a statement of who paid for the work, headed Funding"}  # fmt: skip


@pytest.fixture(autouse=True)
def _one_day(monkeypatch: pytest.MonkeyPatch) -> None:
    class Day(date):
        @classmethod
        def today(cls) -> date:
            return date.fromisoformat(TODAY)

    for module in ("journal_confirm", "journal_pages", "panel.journal_run"):
        monkeypatch.setattr(f"manuscript_guard.{module}.date", Day)


def reply(*entries: object, text: str | None = None, **body: Any) -> HttpResponse:
    said = text if text is not None else json.dumps({"rules": list(entries)})
    return HttpResponse(200, {}, json.dumps({
        "id": "chatcmpl-777", "model": "model-as-served",
        "choices": [{"message": {"role": "assistant", "content": said}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 4321, "completion_tokens": 321}, **body,
    }).encode())  # fmt: skip


class Provider:
    """A transport that answers as it is told, and remembers each request."""

    def __init__(self) -> None:
        self.requests: list = []
        self.answer: HttpResponse | Exception = reply(ABSTRACT, TABLES, FUNDING, LETTER)

    def __call__(self, request, timeout):
        self.requests.append(request)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch) -> Provider:
    stand_in = Provider()
    monkeypatch.setattr(client, "default_transport", stand_in)
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    return stand_in


@pytest.fixture
def paper(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """A paper that says one word everywhere, whose journal has a page and no rule."""
    root = tmp_path / "paper"
    (root / "manuscript").mkdir(parents=True)
    settings = yaml.safe_load((EXAMPLE / "paper.yaml").read_text(encoding="utf-8"))
    settings |= {"title": f"On {OF_THE_PAPER}", "keywords": [OF_THE_PAPER],
                 "target_journal": "a-journal"}  # fmt: skip
    (root / "paper.yaml").write_text(yaml.safe_dump(settings), encoding="utf-8")
    shutil.copy2(EXAMPLE / "authors.yaml", root / "authors.yaml")
    for name in ("main.md", f"{OF_THE_PAPER}.md"):
        (root / "manuscript" / name).write_text(f"# On {OF_THE_PAPER}\n\nIt is {OF_THE_PAPER}.\n",
                                                encoding="utf-8")  # fmt: skip
    saved = tmp_path / "says.txt"
    saved.write_text(SAYS, encoding="utf-8")
    assert main(["journal", str(root), "--begin", "a-journal", "--name", "A journal", "--url",
                 "https://example.invalid/instructions", "--store", str(saved)]) == 0  # fmt: skip
    capsys.readouterr()
    return root


def run(root: Path, capsys: pytest.CaptureFixture[str], *words: str, ends: int = 0) -> dict:
    capsys.readouterr()
    assert main(["journal", str(root), *words, "--json"]) == ends, capsys.readouterr()
    return json.loads(capsys.readouterr().out)


def asks(*words: str, model: str = MODEL, of: str = TYPE) -> tuple[str, ...]:
    return "--propose", "--model", model, "--article-type", of, *words


def rule(said: dict, key: str) -> dict:
    (found,) = [one for one in said["rules"] if one["rule"] == key]
    return found


def change(path: Path, old: str, new: str) -> None:
    text = path.read_bytes().decode("utf-8")
    assert text.count(old) == 1, old
    path.write_bytes(text.replace(old, new).encode("utf-8"))


def files(root: Path) -> dict[str, bytes]:
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in sorted(root.rglob("*")) if path.is_file()}  # fmt: skip


# -------------------------------------------------------------------- what is sent, and when


def test_nothing_of_the_paper_is_sent(paper, provider, capsys) -> None:
    """Not its title, its text, a file's name or a setting: the word that stands for it is in no
    request, in nothing written for the person to read, and in no answer."""
    before = files(paper)
    told = run(paper, capsys, *asks("--dry-run"))
    done = run(paper, capsys, *asks("--yes"))
    (request,) = provider.requests
    new = {name: held for name, held in files(paper).items() if before.get(name) != held}
    assert {name.split("/")[0] for name in new} == {"build", "profiles"}
    sent = [request.body.decode("utf-8"), request.url, json.dumps(told), json.dumps(done)]
    for held in (*sent, *(one.decode("utf-8") for one in new.values()), *new):
        assert OF_THE_PAPER not in held
    for held in ("a-journal", "example.invalid", "A journal", str(paper), "Ada"):
        assert held not in sent[0], "nor the journal's name, its address or a folder"
    assert "no more than 3,500 words" in sent[0] and TYPE in sent[0]
    assert new[told["request"]["file"]] == request.body, "what was shown is what is sent"
    assert KEY not in "".join(one.decode("utf-8") for one in new.values())


def test_without_the_person_s_yes_nothing_is_sent(paper, provider, monkeypatch, capsys) -> None:
    before = files(paper)
    said = run(paper, capsys, *asks(), ends=2)
    assert said["error"]["code"] == "not-sent" and "person's yes" in said["error"]["says"]
    monkeypatch.setattr(commands, "interactive", lambda: True)
    for typed in ("y", "", "no", "yes please"):
        monkeypatch.setattr("builtins.input", lambda _asked, typed=typed: typed)
        assert main(["journal", str(paper), *asks()]) == 2
        out = capsys.readouterr()
        assert "nothing was sent" in out.err and "anything of the paper" in out.out

    def stopped(_asked: str) -> str:
        raise KeyboardInterrupt

    monkeypatch.setattr("builtins.input", stopped)
    assert main(["journal", str(paper), *asks()]) == 2
    assert provider.requests == [] and files(paper) == before
    monkeypatch.setattr("builtins.input", lambda _asked: " Yes ")
    assert main(["journal", str(paper), *asks()]) == 0
    assert len(provider.requests) == 1


def test_a_yes_is_for_what_was_shown_and_nothing_else(paper, provider, capsys) -> None:
    told = run(paper, capsys, *asks("--dry-run"))
    change(paper / PAGE, "no more than 150 words", "no more than 160 words")
    for given, model in ((told["fingerprint"], MODEL), ("0" * 64, MODEL)):
        said = run(paper, capsys, *asks("--yes", "--agreed", given, model=model), ends=2)
        assert said["error"]["code"] == "not-sent"
        assert "not what was agreed" in said["error"]["says"]
    change(paper / PAGE, "no more than 160 words", "no more than 150 words")
    other = run(paper, capsys, *asks("--dry-run", model="openai/model-b"))
    assert other["fingerprint"] != told["fingerprint"]
    assert provider.requests == []
    run(paper, capsys, *asks("--yes", "--agreed", told["fingerprint"]))
    assert len(provider.requests) == 1


def test_in_a_folder_marked_as_somebody_else_s_paper_nothing_is_sent(
    paper, provider, capsys
) -> None:
    (paper / "confidential-paper.yaml").write_text("", encoding="utf-8")
    assert main(["journal", str(paper), *asks("--yes")]) == 2
    assert "Not run" in capsys.readouterr().err and provider.requests == []


def test_a_folder_marked_after_the_yes_is_sent_from_no_more(
    paper, provider, monkeypatch, capsys
) -> None:
    from manuscript_guard.panel import journal_run

    held = journal_run.key_of

    def marked(one, environ=None):
        (paper / "confidential-paper.yaml").write_text("", encoding="utf-8")
        return held(one, environ)

    monkeypatch.setattr(journal_run, "key_of", marked)
    assert main(["journal", str(paper), *asks("--yes")]) == 2
    assert provider.requests == []


@pytest.mark.parametrize("of", ["Systematic review", "zygomorphite", " ", "Short  reporting"])
def test_a_type_of_article_that_is_on_no_page_is_not_sent(paper, provider, of, capsys) -> None:
    said = run(paper, capsys, *asks("--yes", of=of), ends=2)
    assert said["error"]["code"] == "article-type" and provider.requests == []


def test_a_page_of_the_profile_that_is_not_the_journal_s_is_not_sent(
    paper, provider, capsys
) -> None:
    """A profile that names the manuscript as its page would send the manuscript."""
    held = yaml.safe_load((paper / PROFILE).read_text(encoding="utf-8"))
    held["pages"] = [{"page_file": "manuscript/main.md", "retrieved_on": TODAY,
                      "source_url": "https://example.invalid/2"}]  # fmt: skip
    (paper / PROFILE).write_text(yaml.safe_dump(held), encoding="utf-8")
    for words in (("--dry-run",), ("--yes",)):
        said = run(paper, capsys, *asks(*words), ends=2)
        assert said["error"]["code"] in ("refused", "profile"), said["error"]
    assert provider.requests == [] and not (paper / "build").exists()


def test_a_page_that_is_not_stored_cannot_be_read(paper, provider, capsys) -> None:
    (paper / PAGE).unlink()
    said = run(paper, capsys, *asks("--yes"), ends=2)
    assert said["error"]["code"] == "page" and provider.requests == []


def test_every_page_of_the_instructions_is_sent(paper, provider, tmp_path, capsys) -> None:
    more = tmp_path / "figures.txt"
    more.write_text("Figures\n\nA short report has at most three figures.\n", encoding="utf-8")
    run(paper, capsys, "--add", str(more), "--url", "https://example.invalid/figures")
    told = run(paper, capsys, *asks("--dry-run"))
    assert len(told["pages"]) == 2
    provider.answer = reply({"rule": "limits.figures", "values": [3],
                             "quote": "at most three figures"})  # fmt: skip
    said = run(paper, capsys, *asks("--yes"))
    (one,) = rule(said, "limits.figures")["proposals"]
    assert one["value"] == 3 and one["places"][0]["page"] == told["pages"][1]["path"]


def test_the_key_goes_in_its_header_and_a_missing_one_stops_it(
    paper, provider, monkeypatch, capsys
) -> None:
    run(paper, capsys, *asks("--yes"))
    assert provider.requests[0].headers["Authorization"] == f"Bearer {KEY}"
    assert KEY not in provider.requests[0].body.decode("utf-8")
    monkeypatch.delenv("OPENAI_API_KEY")
    said = run(paper, capsys, *asks("--yes", model="openai/model-b"), ends=2)
    assert said["error"]["code"] == "not-sent" and "OPENAI_API_KEY" in said["error"]["says"]
    assert len(provider.requests) == 1


@pytest.mark.parametrize("model", ["model-a", "nobody/model", "openai/"])
def test_a_model_that_nobody_provides_is_refused(paper, provider, model, capsys) -> None:
    said = run(paper, capsys, *asks("--dry-run", model=model), ends=2)
    assert said["error"]["code"] == "model" and provider.requests == []


def test_while_ollama_has_not_said_where_a_model_runs_it_is_not_asked(
    paper, provider, capsys
) -> None:
    told = run(paper, capsys, *asks("--dry-run", model="ollama/gemma"))
    assert told["fingerprint"] is None and told["to"]["goes"] == "not-known"
    (why,) = told["stops"]
    assert "not known whether the journal's page would stay on this machine with gemma" in why
    said = run(paper, capsys, *asks("--yes", model="ollama/gemma"), ends=2)
    assert said["error"]["code"] == "not-sent" and provider.requests == []


def test_a_custodian_s_restriction_is_said_and_does_not_stop_it(paper, provider, capsys) -> None:
    """It is about the data and what is computed from them, and none of it is sent."""
    settings = yaml.safe_load((paper / "paper.yaml").read_text(encoding="utf-8"))
    settings["custodian"] = {"restricts_sending": True}
    (paper / "paper.yaml").write_text(yaml.safe_dump(settings), encoding="utf-8")
    assert run(paper, capsys, *asks("--dry-run"))["custodian"] is True
    capsys.readouterr()
    assert main(["journal", str(paper), *asks("--yes")]) == 0
    assert "custodian restricts sending" in capsys.readouterr().out
    assert len(provider.requests) == 1


def test_a_build_folder_elsewhere_is_not_written_for_a_front_end(
    paper, provider, tmp_path, capsys
) -> None:
    settings = yaml.safe_load((paper / "paper.yaml").read_text(encoding="utf-8"))
    settings["paths"] = {**settings.get("paths", {}), "build": "../shared"}
    (paper / "paper.yaml").write_text(yaml.safe_dump(settings), encoding="utf-8")
    said = run(paper, capsys, *asks("--dry-run"), ends=2)
    assert said["error"]["code"] == "refused" and not (tmp_path / "shared").exists()


def test_the_request_asks_for_the_rules_in_the_form_each_provider_takes(paper) -> None:
    project = load_project(paper)[0]

    def body(name: str) -> tuple[dict, journal.Ask]:
        one = journal.ask(project, "a-journal", name, TYPE)
        return json.loads(one.body), one

    made, one = body(MODEL)
    assert made["response_format"]["json_schema"]["schema"] == journal.ANSWER
    assert made["response_format"]["json_schema"]["name"] == "journal_rules"
    assert one.cap == journal.CAP_TOKENS in made.values() and "reasoning_effort" not in made
    made, _one = body("ollama/gemma")
    assert made["reasoning_effort"] == "none", "one that reasons fills its window and says nothing"
    made, _one = body("anthropic/claude")
    assert made["max_tokens"] == journal.CAP_TOKENS and made["system"] == journal.SYSTEM
    project.paper["review"] = {"max_output_tokens": 900, "timeout_seconds": 77}
    made, one = body(MODEL)
    assert 900 in made.values() and (one.cap, one.timeout) == (900, 77)
    for name, preset in providers.PRESETS.items():
        one = journal.ask(project, "a-journal", f"{name}/model", TYPE)
        capped = preset.api == providers.ANTHROPIC or preset.max_tokens_field is not None
        assert (one.cap is not None) is capped, name


def test_every_rule_a_person_is_asked_about_is_asked_of_the_model() -> None:
    assert list(journal.ASKS) == [*ASKED, "manual"]
    assert journal.ANSWER["properties"]["rules"]["items"]["properties"]["rule"]["enum"] == [
        *ASKED, "manual"]  # fmt: skip
    assert all(f"- {key}: " in journal.SYSTEM for key in journal.ASKS)
    kept = load_schema("journal-reading")["properties"]["refused"]["items"]["properties"]["why"]
    told = load_schema("journal-rules")["$defs"]["reading"]["properties"]["refused"]
    assert list(journal_proposals.REASONS) == kept["enum"]
    assert kept["enum"] == told["items"]["properties"]["why"]["enum"]


@pytest.mark.parametrize(
    ("words", "says"),
    [
        (("--propose",), "needs the --model"),
        (("--propose", "--model", MODEL), "needs the --article-type"),
        (("--model", MODEL), "--model goes with --propose"),
        (("--dry-run",), "--dry-run goes with --propose"),
        (asks("--dry-run", "--yes"), "sends nothing"),
        (asks("--agreed", "a" * 64), "give it with --yes"),
        (asks("--quote", "three of its words"), "--quote is for a rule"),
        (asks("--as", WHO), "--as is for a rule"),
        (asks("--confirm", "limits.tables"), "give one at a time"),
        (asks("--take-out", "limits.tables"), "give one at a time"),
        (asks("--template", "other"), "give one at a time"),
    ],
)
def test_what_does_not_go_with_it(paper, provider, words, says, capsys) -> None:
    assert main(["journal", str(paper), *words]) == 2
    assert says in capsys.readouterr().err and provider.requests == []


# ------------------------------------------------------------------ what of an answer is held


def _pages(root: Path) -> tuple:
    return journal.ask(load_project(root)[0], "a-journal", MODEL, TYPE).profile.pages


ON = "The abstract has no more than 150 words, under the headings Purpose and Outcome."
CITE = "Cite in the Vancouver style, with numbered references."


@pytest.mark.parametrize(
    ("entry", "why"),
    [
        ("limits.tables: 2", "shape"),
        ({"rule": "limits.tables", "values": ["2"]}, "shape"),
        ({"rule": ["limits.tables"], "values": ["2"], "quote": ON}, "shape"),
        ({"rule": "limits.tables", "values": [{"most": 2}], "quote": ON}, "shape"),
        ({"rule": "limits.tables", "values": [2.5], "quote": ON}, "shape"),
        ({"rule": "limits.words", "values": ["150"], "quote": ON}, "unknown-rule"),
        ({"rule": "boxes.of-another-name", "values": ["items_max=3"], "quote": ON}, "unknown-rule"),
        ({"rule": "boxes.key-points", "values": ["3"], "quote": ON}, "value"),
        ({"rule": "boxes.key-points", "values": ["items_max=150"], "quote": ON}, "not-said"),
        ({"rule": "figures.min_dpi", "values": ["photo=300"], "quote": ON}, "value"),
        ({"rule": "limits.abstract_words", "values": ["about 150"], "quote": ON}, "value"),
        ({"rule": "limits.abstract_words", "values": [], "quote": ON}, "value"),
        ({"rule": "limits.abstract_words", "values": ["150", "200"], "quote": ON}, "value"),
        ({"rule": "blinding", "values": ["blind"], "quote": ON}, "value"),
        ({"rule": "manual", "values": [], "quote": ON}, "value"),
        ({"rule": "manual", "values": ["long " * 100], "quote": ON}, "value"),
        ({"rule": "limits.abstract_words", "values": ["150"], "quote": "150 words"}, "few-words"),
        ({"rule": "limits.abstract_words", "values": ["150"], "quote": ""}, "few-words"),
        ({"rule": "limits.abstract_words", "values": ["150"],
          "quote": "The abstract must have no more than 150 words"}, "not-on-page"),
        ({"rule": "manual", "values": ["a letter"], "quote": "Enclose a covering letter"},
         "not-on-page"),
        # The limit of another type of article, with the words of this one.
        ({"rule": "limits.abstract_words", "values": ["300"], "quote": ON}, "number"),
        ({"rule": "submission.main_document", "values": ["pdf"],
          "quote": "Send the main document as a Word file."}, "format"),
        ({"rule": "structure.abstract_headings", "values": ["Purpose", "Methods"], "quote": ON},
         "heading"),
        ({"rule": "structure.required_sections", "values": ["Introduction"], "quote": ON},
         "heading"),
        ({"rule": "structure.abstract_title", "values": ["Summary"], "quote": ON}, "heading"),
        ({"rule": "reporting_guidelines", "values": ["CONSORT"], "quote": ON}, "heading"),
        ({"rule": "required_statements.funding", "values": ["Sources of support"],
          "quote": FUNDING["quote"]}, "heading"),
        # The name of the abstract, which a model gave for a heading inside it.
        ({"rule": "structure.abstract_headings", "values": ["Abstract"], "quote": ON}, "abstract"),
        ({"rule": "required_statements.ethics", "values": [],
          "quote": "State the competing interests of each author."}, "statement"),
        ({"rule": "required_statements.data-availability", "values": [], "quote": ON},
         "statement"),
        # Words that say something else, or another value of the same rule.
        ({"rule": "references", "values": ["Harvard"], "quote": CITE}, "not-said"),
        ({"rule": "references", "values": ["Vancouver", "not-numbered"], "quote": CITE},
         "not-said"),
        ({"rule": "blinding", "values": ["double"], "quote": CITE}, "not-said"),
        ({"rule": "english_variant", "values": ["en-US"], "quote": CITE}, "not-said"),
        ({"rule": "structure.abstract_structured", "values": ["no"], "quote": CITE}, "not-said"),
        ({"rule": "structure.abstract_structured", "values": ["no"], "quote": ON}, "not-said"),
        ({**TABLES, "values": ["1"]}, "number"),
        ({**TABLES, "values": ["0"]}, "number"),
    ],
)  # fmt: skip
def test_what_a_page_does_not_say_is_no_proposal(paper, entry, why) -> None:
    with pytest.raises(NoProposal) as said:
        hold(entry, _pages(paper), paper / PROFILE)
    assert said.value.why == why


@pytest.mark.parametrize(
    ("entry", "value"),
    [
        (ABSTRACT, 150),
        ({**ABSTRACT, "values": [150]}, 150),
        ({**ABSTRACT, "values": 150}, 150),
        ({**ABSTRACT, "quote": "The abstract has\n no more  than 150 words"}, 150),
        ({**ABSTRACT, "confidence": "high"}, 150),
        (TABLES, 2),
        ({"rule": "limits.main_text_words", "values": ["1,500"],
          "quote": "The main text has no more than 1,500 words"}, 1500),
        ({"rule": "structure.abstract_structured", "values": [True], "quote": ON}, True),
        ({"rule": "structure.abstract_headings", "values": ["Purpose", "Outcome"], "quote": ON},
         ["Purpose", "Outcome"]),
        ({"rule": "references", "values": ["Vancouver", "numbered"],
          "quote": "Cite in the Vancouver style, with numbered references."},
         {"style_name": "Vancouver", "numbered": True}),
        ({"rule": "submission.main_document", "values": ["docx"],
          "quote": "Send the main document as a Word file."}, ["docx"]),
        (LETTER, "a letter of one page at the most"),
    ],
)  # fmt: skip
def test_what_a_page_says_is_held_as_the_profile_would_have_it(paper, entry, value) -> None:
    found = hold(entry, _pages(paper), paper / PROFILE)
    assert found.value == value and "  " not in found.quote


def test_a_statement_is_looked_for_under_the_page_s_heading_or_its_usual_one(paper) -> None:
    pages = _pages(paper)
    bare = hold(FUNDING, pages, paper / PROFILE)
    given = hold({**FUNDING, "values": ["Funding"]}, pages, paper / PROFILE)
    assert bare.value["id"] == given.value["id"] == "funding"
    interests = hold({"rule": "required_statements.competing-interests", "values": [""],
                      "quote": "State the competing interests of each author."},
                     pages, paper / PROFILE)  # fmt: skip
    assert "interest" in interests.value["pattern"].casefold()


def test_a_statement_in_another_language_is_not_proposed(paper) -> None:
    """Its words are on the page, and nothing here knows what they name (Known gaps)."""
    words = "Une mention des soutiens est requise, intitulée Soutiens."
    (paper / PAGE).write_text(SAYS + words, encoding="utf-8")
    entry = {"rule": "required_statements.funding", "values": ["Soutiens"], "quote": words}
    with pytest.raises(NoProposal) as said:
        hold(entry, _pages(paper), paper / PROFILE)
    assert said.value.why == "statement"


@pytest.mark.parametrize(
    ("rule", "value", "words"),
    [
        ("blinding", "double", "Double-blind review was dropped in 2020."),
        ("references", "APA", "We moved from the APA style to our own."),
    ],
)
def test_a_value_ruled_out_in_other_words_is_proposed(paper, rule, value, words) -> None:
    """A "not" before it is seen, and one after it that turns it down, and nothing else (Known
    gaps). The person reads the words beside the value before they say yes."""
    (paper / PAGE).write_text(SAYS + words, encoding="utf-8")
    entry = {"rule": rule, "values": [value], "quote": words}
    assert hold(entry, _pages(paper), paper / PROFILE).quote == words


@pytest.mark.parametrize(
    ("rule", "value", "words", "why"),
    [
        ("blinding", "double", "Neither the authors nor the reviewers are named.", "not-said"),
        ("blinding", "double", "L'évaluation se fait en double aveugle.", "not-said"),
        ("english_variant", "en-GB", "Spell as the Oxford dictionary does.", "not-said"),
        ("limits.tables", "0", "A letter is text and nothing else.", "number"),
    ],
)
def test_a_value_said_in_other_words_is_not_proposed(paper, rule, value, words, why) -> None:
    """The ways a page says each are a closed list, in English (Known gaps). Nothing is lost: the
    rule is open, and the person gives it from the page."""
    (paper / PAGE).write_text(SAYS + words, encoding="utf-8")
    with pytest.raises(NoProposal) as said:
        hold({"rule": rule, "values": [value], "quote": words}, _pages(paper), paper / PROFILE)
    assert said.value.why == why


# ---------------------------------------------------------------------- what is kept and given


def test_an_answer_is_kept_as_a_reading_and_as_no_rule(paper, provider, capsys) -> None:
    before = (paper / PROFILE).read_bytes()
    made_up = {"rule": "limits.references", "values": ["30"], "quote": "No more than 30 references"}
    provider.answer = reply(ABSTRACT, ABSTRACT, made_up, LETTER, "nonsense")
    said = run(paper, capsys, *asks("--yes"))
    path = paper / READINGS / f"{TODAY}.openai-model-a.yaml"
    assert said["wrote"] == [{"what": "reading", "path": path.relative_to(paper).as_posix()}]
    assert (paper / PROFILE).read_bytes() == before, "nothing of it is in the profile"
    held = read_structured(path)
    assert validate(held, "journal-reading", path).ok
    assert held["proposals"] == [ABSTRACT, LETTER], "each once"
    assert [one["why"] for one in held["refused"]] == ["not-on-page", "shape"]
    assert "No more than 30 references" in held["refused"][0]["answered"]
    assert held["reader"] == MODEL and held["article_type"] == TYPE
    assert held["pages_sha256"] == pages_digest(_pages(paper))
    made = held["provenance"]
    assert (made["host"], made["model_reported"]) == ("api.openai.com", "model-as-served")
    assert (made["input_tokens"], made["output_tokens"]) == (4321, 321)

    abstract = rule(said, "limits.abstract_words")
    assert abstract["state"] == "proposed" and abstract["value"] is None
    (one,) = abstract["proposals"]
    assert (one["value"], one["quote"]) == (150, ABSTRACT["quote"])
    assert one["places"][0]["line"] == 6 and one["times"] == 1
    assert one["readings"] == [said["readings"][0]["path"]]
    (reading,) = said["readings"]
    assert reading["proposals"] == 2 and reading["old"] is False
    assert [(no["why"], no["times"]) for no in reading["refused"]] == [
        ("shape", 1), ("not-on-page", 1)]  # fmt: skip
    assert [one["value"] for one in said["proposed_manual"]] == LETTER["values"]
    assert "30 references" not in json.dumps(said), "what the page does not say is not shown"
    assert rule(said, "limits.references")["state"] == "open"


def test_nothing_is_checked_against_what_a_model_proposed(paper, provider, capsys) -> None:
    def found() -> list:
        capsys.readouterr()
        main(["check", str(paper), "--json"])
        return json.loads(capsys.readouterr().out)["findings"]

    before = found()
    run(paper, capsys, *asks("--yes"))
    assert found() == before


def test_journal_lists_what_is_proposed_and_by_whom(paper, provider, capsys) -> None:
    provider.answer = reply(ABSTRACT, LETTER, {**TABLES, "values": ["3"]})
    assert main(["journal", str(paper), *asks("--yes")]) == 0
    out = capsys.readouterr().out
    assert "2 proposed" in out
    assert "1 of its entries not taken: 1 gives words that do not say" in out
    assert main(["journal", str(paper)]) == 0
    out = capsys.readouterr().out
    assert f"  proposed     limits.abstract_words  150  ({MODEL}, {TODAY}, for {TYPE})" in out
    assert "  proposed     manual  a letter of one page at the most" in out
    assert "limits.tables" in out.split("nobody has said anything of: ")[1].splitlines()[0]


def test_the_same_request_is_not_paid_for_twice(paper, provider, capsys) -> None:
    run(paper, capsys, *asks("--yes"))
    said = run(paper, capsys, *asks("--yes"))
    assert said["ok"] and said["wrote"] == [] and len(provider.requests) == 1
    told = run(paper, capsys, *asks("--dry-run"))
    assert told["on_file"] == said["readings"][0]["path"] and told["fingerprint"] is None
    (paper / told["on_file"]).unlink()
    run(paper, capsys, *asks("--yes"))
    assert len(provider.requests) == 2
    # The page changed, so it is another request; and a second of a day has a name of its own.
    change(paper / PAGE, "a Word file", "a Word file or in PDF")
    said = run(paper, capsys, *asks("--yes"))
    assert [Path(one["path"]).name for one in said["readings"]] == [
        f"{TODAY}.openai-model-a.2.yaml", f"{TODAY}.openai-model-a.yaml"]  # fmt: skip
    assert len(provider.requests) == 3


def test_a_reading_of_pages_that_changed_is_old_and_says_what_they_still_say(
    paper, provider, capsys
) -> None:
    run(paper, capsys, *asks("--yes"))
    change(paper / PAGE, "no more than two tables", "no more than three tables")
    said = run(paper, capsys)
    (reading,) = said["readings"]
    assert reading["old"] is True and reading["proposals"] == 3
    assert [(one["why"], one["times"]) for one in reading["refused"]] == [("not-on-page", 1)]
    assert rule(said, "limits.abstract_words")["state"] == "proposed"
    assert rule(said, "limits.tables")["state"] == "open"
    # A page that is not stored here is taken as the profile records it; where it records none,
    # nothing tells.
    (paper / PAGE).unlink()
    assert run(paper, capsys)["readings"][0]["old"] is False
    held = yaml.safe_load((paper / PROFILE).read_text(encoding="utf-8"))
    del held["page_sha256"]
    (paper / PROFILE).write_text(yaml.safe_dump(held), encoding="utf-8")
    assert run(paper, capsys)["readings"][0]["old"] is None


def test_a_reading_that_is_changed_by_hand_proposes_nothing_the_page_does_not_say(
    paper, provider, capsys
) -> None:
    run(paper, capsys, *asks("--yes"))
    (path,) = (paper / READINGS).iterdir()
    change(path, "- '150'", "- '140'")
    said = run(paper, capsys)
    assert rule(said, "limits.abstract_words")["state"] == "open"
    assert said["readings"][0]["refused"][0]["why"] == "number"
    path.write_text("schema: [", encoding="utf-8")
    said = run(paper, capsys)
    assert said["ok"] and said["readings"][0]["why_unread"] and not said["proposed_manual"]
    assert main(["journal", str(paper)]) == 0
    assert "cannot be read" in capsys.readouterr().out


def test_two_models_that_say_the_same_make_one_proposal(paper, provider, capsys) -> None:
    run(paper, capsys, *asks("--yes"))
    provider.answer = reply(ABSTRACT, {**TABLES, "quote": "no more than two tables."})
    said = run(paper, capsys, *asks("--yes", model="openai/model-b"))
    (one,) = rule(said, "limits.abstract_words")["proposals"]
    assert len(one["readings"]) == 2
    assert len(rule(said, "limits.tables")["proposals"]) == 2, "two sentences are two proposals"


def _profile_has(root: Path, **blocks: object) -> None:
    held = yaml.safe_load((root / PROFILE).read_text(encoding="utf-8"))
    (root / PROFILE).write_text(yaml.safe_dump(held | blocks), encoding="utf-8")


def _in_profile(root: Path, block: str) -> Any:
    return yaml.safe_load((root / PROFILE).read_text(encoding="utf-8"))[block]


def test_what_the_profile_has_of_the_same_style_stays_and_is_shown(
    paper, provider, monkeypatch, capsys
) -> None:
    """The model gave the style's name. That it numbers is the profile's, and goes with no yes that
    does not say so; the person confirms the two, as they are shown."""
    _profile_has(paper, references={"style_name": "Vancouver", "numbered": True, "csl": "a-style"})
    by_name = {"rule": "references", "values": ["Vancouver"], "quote": CITE}
    provider.answer = reply(by_name, {**by_name, "values": ["Vancouver", "numbered"]})
    said = run(paper, capsys, *asks("--yes"))
    (one,) = rule(said, "references")["proposals"]
    assert one["value"] == {"style_name": "Vancouver", "numbered": True}, "and the two are one"
    run(paper, capsys, "--confirm", "references", "--as", WHO, "--agreed", one["sha256"])
    assert _in_profile(paper, "references") == {
        "style_name": "Vancouver", "numbered": True, "csl": "a-style"}  # fmt: skip
    assert rule(run(paper, capsys), "references")["state"] == "confirmed"


def test_another_style_takes_the_place_of_the_one_there_and_the_question_says_so(
    paper, provider, monkeypatch, capsys
) -> None:
    from manuscript_guard.deposit.remote import command

    _profile_has(paper, references={"style_name": "Harvard", "numbered": False})
    provider.answer = reply({"rule": "references", "values": ["Vancouver"], "quote": CITE})
    run(paper, capsys, *asks("--yes"))
    answers = iter(("n", "y"))
    monkeypatch.setattr(command, "ask_at_terminal", lambda _asked: next(answers))
    _profile_has(paper, quotes={"references": CITE})
    assert main(["journal", str(paper), "--confirm", "--as", WHO]) == 0
    out = capsys.readouterr().out
    assert "  Proposed: Vancouver\n  In place of: Harvard, not numbered\n" in out
    assert _in_profile(paper, "references") == {"style_name": "Vancouver"}


def test_a_statement_s_own_heading_in_the_profile_is_not_replaced_by_the_usual_one(
    paper, provider, monkeypatch, capsys
) -> None:
    from manuscript_guard.deposit.remote import command

    own = {"id": "funding", "pattern": "(?im)^# Sources of support", "why": "The page says so."}
    _profile_has(paper, required_statements=[own])
    provider.answer = reply(FUNDING)
    said = run(paper, capsys, *asks("--yes"))
    (one,) = rule(said, "required_statements.funding")["proposals"]
    assert one["value"] == own and one["quote"] == FUNDING["quote"]
    run(paper, capsys, "--confirm", "required_statements.funding", "--as", WHO, "--agreed",
        one["sha256"])  # fmt: skip
    assert _in_profile(paper, "required_statements") == [own]
    # A heading that the page gives is the proposal, and what goes is under it.
    run(paper, capsys, "--take-out", "required_statements.funding")
    _profile_has(paper, required_statements=[own])
    provider.answer = reply({**FUNDING, "values": ["Funding"]})
    run(paper, capsys, *asks("--yes", model="openai/model-b"))
    asked: list[str] = []
    monkeypatch.setattr(command, "ask_at_terminal", lambda said: asked.append(said) or "n")
    assert main(["journal", str(paper), "--confirm", "--as", WHO]) == 0
    out = capsys.readouterr().out
    assert "  In place of: The page says so.\n" in out
    assert out.count("searched for: (?im)^# Sources of support") >= 2


def test_a_limit_proposed_for_another_type_of_article_says_so(paper, provider, capsys) -> None:
    """Two readings, each for a type of its own, give the abstract two limits."""
    run(paper, capsys, *asks("--yes"))
    provider.answer = reply({**ABSTRACT, "values": ["300"],
                             "quote": "The abstract has no more than 300 words"})  # fmt: skip
    run(paper, capsys, *asks("--yes", of="Original article"))
    assert main(["journal", str(paper)]) == 0
    out = capsys.readouterr().out
    for most, of in (("150", TYPE), ("300", "Original article")):
        assert f"limits.abstract_words  {most}  ({MODEL}, {TODAY}, for {of})" in out
    said = run(paper, capsys)
    types = {one["path"]: one["article_type"] for one in said["readings"]}
    found = rule(said, "limits.abstract_words")["proposals"]
    assert {(one["value"], types[one["readings"][0]]) for one in found} == {
        (150, TYPE), (300, "Original article")}  # fmt: skip


@pytest.mark.parametrize(
    ("answer", "says", "kept"),
    [
        (reply(text="I cannot do that."), "JSON", True),
        (reply(text=json.dumps({"limits": []})), "rules", True),
        (reply(text=json.dumps({"rules": "none"})), "rules", True),
        (reply(text=json.dumps({"rules": [ABSTRACT] * 201})), "rules", True),
        (reply(text=json.dumps({"rules": [{**LETTER, "values": [f"use {KEY}"]}]})), "key", True),
        (reply(text=""), "no text", False),
        (HttpResponse(401, {}, b"{}"), "refused", False),
        (HttpResponse(302, {}, b"{}"), "what was sent to another host", False),
        (TransportError("timeout", "no answer in 600 s"), "no answer", False),
    ],
)
def test_an_answer_that_is_no_list_of_rules_is_no_reading(
    paper, provider, answer, says, kept, capsys
) -> None:
    provider.answer = answer
    said = run(paper, capsys, *asks("--yes"), ends=2)
    assert said["error"]["code"] == "no-answer" and says in said["error"]["says"]
    assert "manuscript" not in said["error"]["says"].replace("manuscript-guard", "")
    assert not (paper / READINGS).exists() and said["readings"] == []
    written = list((paper / "build" / "journal" / "refused").glob("*.txt"))
    assert bool(written) is kept
    assert not any(KEY in one.read_text(encoding="utf-8") for one in written)
    assert KEY not in json.dumps(said)


def test_a_model_that_finds_no_rule_has_read_the_page(paper, provider, capsys) -> None:
    provider.answer = reply()
    said = run(paper, capsys, *asks("--yes"))
    assert said["readings"][0]["proposals"] == 0 and len(said["wrote"]) == 1


# ------------------------------------------------------------------------ what a person confirms


def test_a_person_confirms_what_a_model_proposed_by_its_digest(paper, provider, capsys) -> None:
    said = run(paper, capsys, *asks("--yes"))
    (one,) = rule(said, "limits.abstract_words")["proposals"]
    said = run(paper, capsys, "--confirm", "limits.abstract_words", "--as", WHO, "--agreed",
               one["sha256"])  # fmt: skip
    now = rule(said, "limits.abstract_words")
    assert (now["state"], now["value"], now["quote"]) == ("confirmed", 150, ABSTRACT["quote"])
    assert now["person"]["by"] == WHO and now["proposals"] == [] and now["sha256"] == one["sha256"]
    held = read_structured(paper / PROFILE)
    assert validate(held, "journal", paper / PROFILE).ok and held["limits"]["abstract_words"] == 150
    assert MODEL not in (paper / PROFILE).read_text(encoding="utf-8"), "the word is the person's"
    for key, state in (("required_statements.funding", "proposed"), ("limits.tables", "proposed")):
        assert rule(said, key)["state"] == state
    statement_ = rule(said, "required_statements.funding")["proposals"][0]
    said = run(paper, capsys, "--confirm", "required_statements.funding", "--as", WHO, "--agreed",
               statement_["sha256"])  # fmt: skip
    assert rule(said, "required_statements.funding")["value"] == statement_["value"]


def test_the_one_proposal_is_confirmed_by_the_rule_s_name_and_two_are_not(
    paper, provider, capsys
) -> None:
    run(paper, capsys, *asks("--yes"))
    said = run(paper, capsys, "--confirm", "limits.tables", "--as", WHO)
    assert rule(said, "limits.tables")["value"] == 2
    provider.answer = reply({**ABSTRACT, "quote": ON})
    run(paper, capsys, *asks("--yes", model="openai/model-b"))
    said = run(paper, capsys, "--confirm", "limits.abstract_words", "--as", WHO, ends=2)
    assert said["error"]["code"] == "value" and "2 different rules" in said["error"]["says"]
    said = run(paper, capsys, "--confirm", "limits.abstract_words", "--value", "150", "--quote",
               ON, "--as", WHO)  # fmt: skip
    assert rule(said, "limits.abstract_words")["state"] == "confirmed"


def test_what_a_person_settled_is_proposed_no_more(paper, provider, capsys) -> None:
    said = run(paper, capsys, *asks("--yes"))
    (tables,) = rule(said, "limits.tables")["proposals"]
    said = run(paper, capsys, "--no-rule", "limits.tables", "--as", WHO)
    assert rule(said, "limits.tables")["proposals"] == []
    for given in (("--agreed", tables["sha256"]), ()):
        said = run(paper, capsys, "--confirm", "limits.tables", "--as", WHO, *given, ends=2)
        assert said["error"]["code"] == ("changed" if given else "value")
    # The profile states another that nobody confirmed: what the model says stands beside it.
    run(paper, capsys, "--take-out", "limits.tables")
    held = yaml.safe_load((paper / PROFILE).read_text(encoding="utf-8"))
    held |= {"limits": {"tables": 3}, "quotes": {"limits.tables": "no more than two tables"}}
    (paper / PROFILE).write_text(yaml.safe_dump(held), encoding="utf-8")
    now = rule(run(paper, capsys), "limits.tables")
    assert now["state"] == "unconfirmed" and now["value"] == 3
    assert [one["value"] for one in now["proposals"]] == [2]


def test_at_a_terminal_what_is_proposed_is_asked_about_one_by_one(
    paper, provider, monkeypatch, capsys
) -> None:
    run(paper, capsys, *asks("--yes"))
    provider.answer = reply({**ABSTRACT, "quote": ON}, TABLES)
    run(paper, capsys, *asks("--yes", model="openai/model-b"))
    change(paper / PAGE, "Every article", "Each article")
    left = ["y", "n", "y", "y"]
    monkeypatch.setattr("manuscript_guard.deposit.remote.command.ask_at_terminal",
                        lambda _asked: left.pop(0))  # fmt: skip
    capsys.readouterr()
    assert main(["journal", str(paper), "--confirm", "--as", WHO]) == 0
    out = capsys.readouterr().out
    assert left == [], "the second sentence of a rule that is confirmed is not asked about"
    assert "limits.abstract_words, proposed by openai/model-" in out
    assert "the pages were changed since" in out and "Proposed: 150" in out
    assert "3 of 4 confirmed by Ada Example" in out
    held = read_structured(paper / PROFILE)
    assert list(held["confirmed"]) == ["limits.abstract_words", "required_statements.funding"]
    assert held["manual"] == [{"rule": LETTER["values"][0], "quote": LETTER["quote"]}]
    assert run(paper, capsys)["proposed_manual"] == [], "it is in the profile now"


# ----------------------------------------------------------------- the statement of AI use


def test_a_model_that_read_the_journal_s_page_alone_is_told_and_not_asked_of_the_statement(
    paper, provider, monkeypatch, capsys
) -> None:
    """The one exception to "each model on record is named" (Basile, 2027-01-01). It stands in one
    place: with nothing in `NOT_NEEDED` the model is named like any other."""
    assert main(["declare", "ai-use", str(paper), "--as", "Ada Example", "--none"]) == 0
    project = load_project(paper)[0]
    before = ai_use.wanted(project), statement.ai_use_statement(project)
    run(paper, capsys, *asks("--yes"))
    project = load_project(paper)[0]
    assert ai_use.model_work(project) == [] and ai_use.wanted(project) == before[0] == []
    assert statement.ai_use_statement(project) == before[1]
    (apart,) = ai_use.not_needed(project)
    assert (apart.provider, apart.model, apart.on) == ("openai", "model-a", TODAY)
    said = ai_use.describe(project)
    assert said[0] == "No record shows a model's work on the paper."
    assert f"  model-a read the journal's page: 1 record(s), {TODAY}" in said
    told = {one["kind"]: one for one in ai_use_told.told(project)["kinds"]}
    assert len(told["journal-page-reading"]["records"]) == 1
    assert [name for name, one in told.items() if not one["in_statement"]] == [
        "journal-page-reading"]  # fmt: skip

    monkeypatch.setattr(ai_use, "NOT_NEEDED", ())
    assert [one.shown for one in ai_use.wanted(project)] == ["model-a"]
    assert "read the journal's page" in str(statement.ai_use_statement(project).plain)
    assert ai_use.not_needed(project) == []
    assert all(one["in_statement"] for one in ai_use_told.told(project)["kinds"])


@pytest.mark.parametrize(
    ("had", "value", "quote", "told"),
    [
        ({"style_name": "Vancouver", "numbered": False}, {"style_name": "Vancouver"}, CITE,
         "Vancouver, not numbered"),
        ({"numbered": True}, {"style_name": "Harvard"}, "Use the Harvard (author-date) style.",
         "numbered"),
    ],
    ids=["the quote says the other thing", "the profile names no style"],
)  # fmt: skip
def test_what_the_profile_has_is_not_laid_beside_words_that_say_the_other_thing(
    had: dict[str, object], value: dict[str, object], quote: str, told: str
) -> None:
    from manuscript_guard.journal_confirm import rule_digest
    from manuscript_guard.journal_proposals import Held, over

    one = Held("references", value, quote, rule_digest("references", value, quote), False)
    assert over(one, had) == one, told
