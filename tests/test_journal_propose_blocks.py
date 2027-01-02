"""What a model proposes of the boxes, the graphical abstract and the figures' files (`journal
--propose`). The page and the answers are invented, and the provider is a stand-in."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from test_journal_propose import (  # noqa: F401 - the fixtures are used by name
    PROFILE,
    WHO,
    _one_day,
    _pages,
    asks,
    paper,
    provider,
    reply,
    rule,
    run,
)

from manuscript_guard.cli import main
from manuscript_guard.contracts.project import load_project
from manuscript_guard.journal_blocks import KEYS
from manuscript_guard.journal_proposals import hold, over, sorted_out
from manuscript_guard.panel import journal

HIGHLIGHTS = ("Highlights are mandatory: three to five bullet points, each of at most 85 "
              "characters with the spaces.")  # fmt: skip
PICTURE = "The graphical abstract is at least 1,200 x 600 pixels (width x height), as PNG or TIFF."
ART = "Figures need 300 dpi for photographs and 1,000 dpi for line art."
WIDTHS = "A figure is 8.5 cm or 17.5 cm wide."
BOX = {"rule": "boxes.highlights", "quote": HIGHLIGHTS,
       "values": ["required=yes", "items_min=3", "items_max=5", "item_max_chars=85"]}  # fmt: skip
KINDS = {"rule": "figures.min_dpi", "values": ["halftone=300", "line_art=1000"], "quote": ART}


@pytest.fixture
def blocks(paper: Path, tmp_path: Path, capsys) -> Path:  # noqa: F811
    """The paper, whose journal has a further page with its rules for the three blocks."""
    saved = tmp_path / "blocks.txt"
    saved.write_text("\n".join(("Artwork", HIGHLIGHTS, PICTURE, ART, WIDTHS, "")), encoding="utf-8")
    assert main(["journal", str(paper), "--add", str(saved), "--url",
                 "https://example.invalid/artwork"]) == 0, capsys.readouterr()  # fmt: skip
    capsys.readouterr()
    return paper


def profile(root: Path) -> dict:
    return yaml.safe_load((root / PROFILE).read_text(encoding="utf-8"))


def had(root: Path, text: str) -> None:
    with (root / PROFILE).open("a", encoding="utf-8", newline="\n") as file:
        file.write("\n" + text)


@pytest.mark.parametrize(
    ("entry", "value"),
    [
        (BOX, {"id": "highlights", "heading": "^highlights$", "required": True, "items_min": 3,
               "items_max": 5, "item_max_chars": 85}),
        (KINDS, {"halftone": 300, "line_art": 1000}),
        ({"rule": "graphical_abstract.min_width_px", "values": ["1,200"], "quote": PICTURE}, 1200),
        ({"rule": "graphical_abstract.formats", "values": ["png", "tiff"], "quote": PICTURE},
         ["png", "tiff"]),
        ({"rule": "figures.widths_mm", "values": ["85", 175], "quote": WIDTHS}, [85, 175]),
    ],
)  # fmt: skip
def test_what_the_page_says_of_a_block_is_held(blocks, entry, value) -> None:
    assert hold(entry, _pages(blocks), blocks / PROFILE).value == value


def test_a_box_is_proposed_and_confirmed_like_any_other_rule(blocks, provider, capsys) -> None:  # noqa: F811
    provider.answer = reply(BOX, KINDS)
    said = rule(run(blocks, capsys, *asks("--yes")), "boxes.highlights")
    (one,) = said["proposals"]
    assert (said["state"], one["quote"], one["left_out"]) == ("proposed", HIGHLIGHTS, [])
    assert "boxes" not in profile(blocks)
    run(blocks, capsys, "--confirm", "boxes.highlights", "--as", WHO, "--agreed", one["sha256"])
    assert profile(blocks)["boxes"] == [one["value"]]
    assert profile(blocks)["confirmed"]["boxes.highlights"]["by"] == WHO


def test_a_value_of_a_box_that_its_words_do_not_say_is_left_out_of_it(
    blocks, provider, capsys  # noqa: F811
) -> None:  # fmt: skip
    """The others are proposed, in one box, and the file keeps those alone."""
    provider.answer = reply({**BOX, "values": [*BOX["values"], "max_words=85", "file=separate",
                                               "heading=Highlights", "items=3"]})  # fmt: skip
    said = run(blocks, capsys, *asks("--yes"))
    (one,) = rule(said, "boxes.highlights")["proposals"]
    assert set(one["value"]) == {"id", "heading", "required", "items_min", "items_max",
                                 "item_max_chars"}  # fmt: skip
    (reading,) = said["readings"]
    assert {each["why"]: each["times"] for each in reading["refused"]} == {
        "not-said": 2, "value": 2}  # fmt: skip
    kept = yaml.safe_load((blocks / reading["path"]).read_text(encoding="utf-8"))
    assert kept["proposals"] == [BOX]
    assert json.loads(kept["refused"][0]["answered"])["values"] == ["max_words=85"]


@pytest.mark.parametrize(
    ("entry", "why"),
    [
        # The least is above the most, which no box can have, whatever the words say.
        ({**BOX, "values": ["items_min=5", "items_max=3"]}, "value"),
        ({**BOX, "values": ["items_min=85", "items_max=85"]}, "not-said"),
        ({**BOX, "quote": "three to five points"}, "not-on-page"),
        ({**BOX, "values": ["required=yes", "required=no"]}, "not-said"),
        ({**KINDS, "values": ["halftone=1000", "line_art=300"]}, "not-said"),
    ],
)  # fmt: skip
def test_a_box_with_nothing_that_its_words_say_is_counted_once(blocks, entry, why) -> None:
    holds, refused = sorted_out([entry], _pages(blocks), blocks / PROFILE)
    assert (holds, refused) == ([], [(entry, why)])


OLD = """boxes:
  - id: highlights
    heading: "^(?:highlights|main points)$"
    items_max: 5
    max_words: 400
    file: separate
"""


def test_a_number_of_the_profile_s_box_that_the_words_do_not_say_is_named(
    blocks, provider, capsys, monkeypatch  # noqa: F811
) -> None:  # fmt: skip
    """A box has one sentence of the page, and G4 holds each number of it to that sentence. What is
    no number stays, and so does the heading the box is looked for under."""
    had(blocks, OLD)
    provider.answer = reply(BOX)
    (one,) = rule(run(blocks, capsys, *asks("--yes")), "boxes.highlights")["proposals"]
    assert one["left_out"] == ["max_words=400"]
    assert one["value"] == {
        "id": "highlights", "heading": "^(?:highlights|main points)$", "file": "separate",
        "required": True, "items_min": 3, "items_max": 5, "item_max_chars": 85}  # fmt: skip
    answers = iter(("y",))  # the profile's own box has no words of the page, and is not asked about
    monkeypatch.setattr("manuscript_guard.deposit.remote.command.ask_at_terminal",
                        lambda _question: next(answers))  # fmt: skip
    assert main(["journal", str(blocks), "--confirm", "--as", WHO]) == 0
    out = capsys.readouterr().out
    assert "A yes takes out max_words=400, which these words do not say" in out
    (box,) = profile(blocks)["boxes"]
    assert box == one["value"]


def test_what_the_profile_has_of_each_kind_of_figure_stays_where_the_words_say_it(blocks) -> None:
    one = hold({**KINDS, "values": ["halftone=300"]}, _pages(blocks), blocks / PROFILE)
    laid = over(one, {"line_art": 1000, "combination": 600})
    assert (laid.value, laid.left_out) == ({"halftone": 300, "line_art": 1000},
                                           ("combination=600",))  # fmt: skip


def test_a_page_of_the_graphical_abstract_s_own_is_sent_and_that_of_the_sharing_policy_is_not(
    blocks, tmp_path  # noqa: F811
) -> None:  # fmt: skip
    sources = blocks / "profiles" / "journals" / "sources"
    (sources / "picture.txt").write_text("Graphical abstract\nIt has one panel.\n",
                                         encoding="utf-8")  # fmt: skip
    (sources / "policy.txt").write_text("The policy on sharing data\n", encoding="utf-8")
    had(blocks, """graphical_abstract:
  page_file: profiles/journals/sources/picture.txt
  max_words: 40
sharing:
  accepted:
    where: [personal-site]
  page_file: profiles/journals/sources/policy.txt
""")
    project = load_project(blocks)[0]
    sent = journal.ask(project, "a-journal", "openai/gpt-5", "Short report")
    assert "It has one panel." in sent.user and "The policy on sharing data" not in sent.user


def test_the_model_is_told_how_to_give_each_field_of_a_box() -> None:
    from manuscript_guard.contracts._schema import load_schema

    fields = load_schema("journal")["properties"]["boxes"]["items"]["properties"]
    told = journal.SYSTEM.partition("By name")[2]
    not_given = ("id", "heading", "environment", "page_file", "page_sha256")
    assert all(name in told for name in fields if name not in not_given)
    assert all(kind in told for kind in ("halftone", "combination", "line_art"))
    assert all(f"- {key}: " in journal.SYSTEM for block in KEYS.values() for key in block)
