"""A wording a reader of the panel asks for, taken or refused at its place in the text
(`review/suggestions`, `assistant/accept`, `assistant/refuse`).

`serve` is a process, as in `test_serve`. No provider is called: the readings are files.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml
from held_json import validator
from suggesting import READING, ROUND, finding, reading, with_edits

pytest.importorskip("pygls")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_confidential_agents import mark  # noqa: E402
from test_serve import Serve  # noqa: E402
from test_serve_assistant import result  # noqa: E402
from test_serve_text import MAIN  # noqa: E402

from manuscript_guard import hold  # noqa: E402
from manuscript_guard.contracts import load_project  # noqa: E402
from manuscript_guard.gates.ai_use import model_work  # noqa: E402
from manuscript_guard.gates.review import reading_digest  # noqa: E402
from manuscript_guard.serve import suggested, texts  # noqa: E402
from manuscript_guard.serve.proposals import NOT_TAKEN  # noqa: E402

AIM = ("asks whether", "asks if")
LAST = ("specifically", "in particular")
#: One of two parts, each of which can be taken without the other.
PARTS = ("asks whether the signal extends", "tests if the signal reaches")
#: Error -32602 of JSON-RPC.
INVALID = -32602


@pytest.fixture(scope="module")
def served(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Serve]:
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv(hold.FOLDER, str(tmp_path_factory.mktemp("holds")))
        server = Serve()
        yield server
        server.end()


def refused(said: dict[str, Any], code: int) -> dict[str, Any]:
    """The error `said` is, which has this `code`."""
    assert said.get("error", {}).get("code") == code, said
    return said["error"]


def on_disk(project: Path) -> str:
    return (project / MAIN).read_text(encoding="utf-8")


def offered(served: Serve, project: Path, **more: Any) -> list[dict[str, Any]]:
    """The changes held for an answer, once the round's wordings are asked for."""
    said = result(served.ask("review/suggestions", folder=str(project), **{"round": ROUND, **more}))
    assert not list(validator("review-suggestions-offered").iter_errors(said))
    rows = said["suggestions"]["suggestions"]
    for one in said["proposals"]:
        row, change = rows[one["suggestion"] - 1], one["change"]
        assert row["state"] == "stands" and row["old"] in " ".join(change["passage"].split())
    return [one["change"] for one in said["proposals"]]


def accepts(served: Serve, project: Path, one: dict[str, Any], **more: Any) -> dict[str, Any]:
    return served.ask("assistant/accept", **{
        "proposal": one["proposal"], "text": on_disk(project), "digest": texts._digest(
            (project / MAIN).read_bytes()), **more})  # fmt: skip


def answer(project: Path, at: int = -1) -> dict[str, Any]:
    """What the record says of a finding, once it is seen to be sealed as it was."""
    document = reading(project)
    assert document["reading_sha256"] == reading_digest(document)
    held = document["findings"][at]
    return {key: held[key] for key in ("resolution", "overridden", "overridden_by") if key in held}


def test_the_document_says_that_it_can_be_asked_for(served: Serve) -> None:
    said = result(served.ask("capabilities"))
    assert "review/suggestions" in said["assistant"]["requests"]
    assert "review-suggestions-offered.schema.json" in said["assistant"]["schemas"]
    assert "review-suggestions-offered.schema.json" in said["output_schemas"]


# ------------------------------------------------------------------------------- taking one


def test_a_wording_is_taken_in_the_text_and_answers_its_finding(
    served: Serve, project: Path
) -> None:
    with_edits(project, finding("r8-pe-02", AIM))
    was, before = on_disk(project), (project / READING).read_bytes()
    one, = offered(served, project)
    assert on_disk(project) == was and (project / READING).read_bytes() == before
    assert (one["passage"], one["words"], one["purpose"]) == (*AIM, "editing")
    assert one["why"] == "Finding r8-pe-02 is about the wording."
    done = result(accepts(served, project, one))
    assert not list(validator("assistant-accepted").iter_errors(done))
    assert on_disk(project) == was.replace(*AIM) == done["text"]
    assert done["digest"] == texts._digest((project / MAIN).read_bytes())
    assert done["taken"] == "as proposed"
    said = answer(project)["resolution"]
    assert said.startswith("Edited in the text as pharmacoepidemiologist")
    assert said.endswith("suggested: “asks whether” now reads “asks if”.")
    # Taken once: it is gone from what waits, and from what is offered.
    assert refused(accepts(served, project, one), NOT_TAKEN)["data"]["why"] == "gone"
    assert offered(served, project) == []


def counted(project: Path) -> int:
    """In how many findings of the reading the statement on how AI was used says that a wording of
    the model's was taken."""
    held, _ = load_project(project)
    return sum(one.taken for one in model_work(held) if one.record == READING.as_posix())


def read_by_a_model(project: Path) -> None:
    document = reading(project)
    document["reviewed_by"] = "openai/gpt-5.1"
    (project / READING).write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")


@pytest.mark.parametrize(
    "asked, words, more, opening",
    [(AIM, None, 1, "Edited in the text as"),
     (PARTS, "tests if the signal extends", 1, "Edited in the text as"),
     (AIM, "wants to know if", 0, "Edited in the text after what")],
    ids=["as-asked", "in-part", "in-their-own-words"],
)  # fmt: skip
def test_the_statement_on_how_ai_was_used_counts_the_model_s_words_and_not_the_author_s(
    asked: tuple[str, str], words: str | None, more: int, opening: str, served: Serve,
    project: Path,
) -> None:  # fmt: skip
    read_by_a_model(project)
    with_edits(project, finding("r8-pe-02", asked))
    before = counted(project)
    one, = offered(served, project)
    result(accepts(served, project, one, **({"words": words} if words else {})))
    assert counted(project) == before + more
    assert answer(project)["resolution"].startswith(f"{opening} ")


@pytest.mark.parametrize("own", ["first", "last", "both"])
def test_a_finding_of_two_wordings_counts_where_one_is_the_model_s(
    own: str, served: Serve, project: Path
) -> None:
    read_by_a_model(project)
    with_edits(project, finding("r8-pe-02", AIM, LAST))
    before = counted(project)
    first, last = offered(served, project)
    result(accepts(served, project, first, **(
        {"words": "wants to know if"} if own != "last" else {})))  # fmt: skip
    result(accepts(served, project, last, **({"words": "above all"} if own != "first" else {})))
    assert counted(project) == before + (own != "both")
    said = answer(project)["resolution"]
    assert said.count("Edited in the text") == 1 and said.count(" now reads ") == 2
    assert said.count("in the author's own words") == (2 if own == "both" else 1)
    assert offered(served, project) == []


@pytest.mark.parametrize(
    "asked, took, how, says",
    [
        (PARTS, "tests if the signal extends", "in part",
         "now reads “tests if the signal extends”, taken in part."),
        (AIM, "wants to know if", "changed",
         "now reads “wants to know if”, in the author's own words."),
    ],
)  # fmt: skip
def test_what_the_person_made_of_it_is_what_the_record_says(
    asked: tuple[str, str], took: str, how: str, says: str, served: Serve, project: Path
) -> None:
    with_edits(project, finding("r8-pe-02", asked))
    one, = offered(served, project)
    done = result(accepts(served, project, one, words=took))
    assert done["taken"] == how and took in on_disk(project)
    assert answer(project)["resolution"].endswith(says)


def test_what_was_typed_and_not_saved_is_saved_with_it(served: Serve, project: Path) -> None:
    with_edits(project, finding("r8-pe-02", AIM))
    one, = offered(served, project)
    typed = on_disk(project) + "\nOne more sentence.\n"
    result(accepts(served, project, one, text=typed))
    assert on_disk(project) == typed.replace(*AIM)


def test_each_of_two_wordings_is_said_in_the_one_answer(served: Serve, project: Path) -> None:
    with_edits(project, finding("r8-pe-02", AIM, LAST))
    first, second = offered(served, project)
    result(accepts(served, project, first))
    # The other is still held, and is offered again as well.
    again, = offered(served, project)
    assert again["passage"] == second["passage"]
    result(accepts(served, project, again))
    assert answer(project)["resolution"].endswith(
        "“asks whether” now reads “asks if”; “specifically” now reads “in particular”.")
    assert offered(served, project) == []


# Each its own words: pytest gives the second paper the folder of the first, and this `serve`
# knows what was turned down there.
@pytest.mark.parametrize("first, last", [("taken", LAST), ("refused", (LAST[0], "above all"))])
def test_one_that_is_refused_beside_one_that_is_taken_is_named_with_it(
    first: str, last: tuple[str, str], served: Serve, project: Path
) -> None:
    with_edits(project, finding("r8-pe-02", AIM, last))
    one, other = offered(served, project)
    if first == "taken":
        result(accepts(served, project, one))
    assert result(served.ask("assistant/refuse", proposal=other["proposal"])) is None
    if first == "refused":
        assert answer(project) == {}
        result(accepts(served, project, one))
    assert answer(project)["resolution"].endswith(
        "“asks whether” now reads “asks if”; the edit to “specifically” was refused.")
    assert offered(served, project) == []


def test_words_that_stand_in_a_comment_too_are_quoted_with_what_is_beside_them(
    served: Serve, project: Path
) -> None:
    """A passage is looked for to the letter, and a comment is no place for a wording."""
    text = on_disk(project).replace("# Methods\n", "<!-- it asks whether -->\n\n# Methods\n")
    (project / MAIN).write_text(text, encoding="utf-8")
    with_edits(project, finding("r8-pe-02", AIM))
    one, = offered(served, project)
    assert text.count(one["passage"]) == 1 and AIM[0] in one["passage"]
    result(accepts(served, project, one))
    assert on_disk(project) == text.replace("analysis asks whether", "analysis asks if")
    assert answer(project)["resolution"].endswith("“asks whether” now reads “asks if”.")


# ------------------------------------------------------------------------- what is not taken


def nothing_changed(project: Path, act: Any) -> dict[str, Any]:
    """The error `act` is answered with, where neither file was written."""
    before = (project / MAIN).read_bytes(), (project / READING).read_bytes()
    said = act()
    assert ((project / MAIN).read_bytes(), (project / READING).read_bytes()) == before
    return said


def test_words_of_the_person_s_are_held_to_the_same_rule(served: Serve, project: Path) -> None:
    with_edits(project, finding("r8-pe-02", AIM))
    one, = offered(served, project)
    said = nothing_changed(project, lambda: refused(
        accepts(served, project, one, words="asks, of 12 reports, if"), NOT_TAKEN))  # fmt: skip
    assert said["data"]["why"] == "facts" and "12" in said["message"]
    result(accepts(served, project, one))  # it waited


def test_it_is_no_new_sentence_whatever_it_is_said_to_be(served: Serve, project: Path) -> None:
    """In a new sentence the assistant drafts, a result may come in. A wording brings none."""
    with_edits(project, finding("r8-pe-02", AIM))
    one, = offered(served, project)
    said = nothing_changed(project, lambda: refused(
        accepts(served, project, one, purpose="drafting"), INVALID))  # fmt: skip
    assert "purpose" in said["message"]


@pytest.mark.parametrize("what", ["answered", "another wording", "another finding"])
def test_a_record_that_is_not_as_it_was_read_keeps_the_wording_out(
    what: str, served: Serve, project: Path
) -> None:
    with_edits(project, finding("r8-pe-02", AIM))
    one, = offered(served, project)
    document = reading(project)
    last = document["findings"][-1]
    if what == "answered":
        last["resolution"] = "The sentence was taken out."
    elif what == "another wording":
        last["edits"][0]["new"] = "never asks"
    else:  # the wording is the one that was shown, and the seal is not
        last["finding"] = "Something the reader never wrote."
    (project / READING).write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")
    said = nothing_changed(project, lambda: refused(
        accepts(served, project, one), NOT_TAKEN))  # fmt: skip
    assert said["data"]["why"] == "answered" and "r8-pe-02" in said["message"]


def test_a_text_that_changed_since_is_not_written_and_its_finding_stays_open(
    served: Serve, project: Path
) -> None:
    with_edits(project, finding("r8-pe-02", AIM))
    one, = offered(served, project)
    nothing_changed(project, lambda: refused(
        accepts(served, project, one, digest="0" * 64), texts.CHANGED))  # fmt: skip


@pytest.mark.parametrize("saved", [True, False], ids=["saved", "in-the-window"])
@pytest.mark.parametrize("elsewhere", ["", "She asks whether it works.\n\n"],
                         ids=["there-alone", "and-elsewhere"])  # fmt: skip
def test_a_sentence_put_in_a_comment_since_is_no_place_for_it(
    elsewhere: str, saved: bool, served: Serve, project: Path
) -> None:
    """The passage is there to the letter, and what the paper prints would not change. Nor is it
    where the words stand once more, in a sentence nobody was shown."""
    text = on_disk(project).replace("# Methods\n", "<!-- it asks whether -->\n\n# Methods\n")
    (project / MAIN).write_text(text, encoding="utf-8")
    with_edits(project, finding("r8-pe-02", AIM))
    one, = offered(served, project)
    line = next(line for line in text.split("\n") if one["passage"] in line)
    hidden = text.replace(line, f"{elsewhere}<!-- {line} -->")
    assert hidden.count(one["passage"]) == 1
    if saved:
        (project / MAIN).write_text(hidden, encoding="utf-8")
    said = nothing_changed(project, lambda: refused(
        accepts(served, project, one, text=hidden), NOT_TAKEN))  # fmt: skip
    assert said["data"]["why"] == "no-place"


def test_a_sentence_that_moved_down_the_file_is_changed_where_it_is(
    served: Serve, project: Path
) -> None:
    with_edits(project, finding("r8-pe-02", AIM))
    one, = offered(served, project)
    line = next(line for line in on_disk(project).split("\n") if AIM[0] in line)
    moved = on_disk(project).replace(line, f"A paragraph of its own.\n\n{line}")
    result(accepts(served, project, one, text=moved))
    assert on_disk(project) == moved.replace(*AIM)


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows holds an open file")
@pytest.mark.parametrize("which", [MAIN, READING.as_posix()])
def test_where_one_file_cannot_be_written_neither_is(
    which: str, served: Serve, project: Path
) -> None:
    with_edits(project, finding("r8-pe-02", AIM))
    one, = offered(served, project)
    with (project / which).open("rb"):
        said = served.ask("assistant/accept", proposal=one["proposal"], text=on_disk(project),
                          digest=one["digest"])  # fmt: skip
    assert said["error"]["code"] in (texts.NOT_SAVED, texts.CHANGED)
    assert AIM[0] in on_disk(project) and answer(project) == {}
    result(accepts(served, project, one))


# ------------------------------------------------------------------------------ refusing one


def test_one_refused_without_a_reason_leaves_its_finding_open(served: Serve, project: Path) -> None:
    with_edits(project, finding("r8-pe-02", AIM))
    one, = offered(served, project)
    nothing_changed(project, lambda: result(
        served.ask("assistant/refuse", proposal=one["proposal"])))  # fmt: skip
    assert offered(served, project) == [], "it was turned down"
    said = result(served.ask("review/suggestions", folder=str(project), round=ROUND))
    row, = said["suggestions"]["suggestions"]
    assert (row["state"], row["answered"]) == ("stands", False)


def test_a_refusal_is_of_those_words_and_not_of_their_place_in_the_record(
    served: Serve, project: Path
) -> None:
    """A reading that takes the place of another asks for what it asks for, and an answer to it
    names no wording it never had."""
    before = (project / READING).read_bytes()
    with_edits(project, finding("r8-pe-02", AIM, LAST))
    one, other = offered(served, project)
    for name in (one, other):
        result(served.ask("assistant/refuse", proposal=name["proposal"]))
    assert offered(served, project) == []
    (project / READING).write_bytes(before)
    with_edits(project, finding("r8-pe-02", (AIM[0], "tests whether")))
    again, = offered(served, project)
    result(accepts(served, project, again))
    assert answer(project)["resolution"].endswith("“asks whether” now reads “tests whether”.")


def test_one_refused_with_a_reason_answers_its_finding_for_the_author_who_gives_it(
    served: Serve, project: Path
) -> None:
    with_edits(project, finding("r8-pe-02", AIM))
    one, = offered(served, project)
    was, reason = on_disk(project), "The aim is a question, and stays one."
    for by in (None, "Nobody Of That Name"):
        said = nothing_changed(project, lambda by=by: refused(served.ask(
            "assistant/refuse", proposal=one["proposal"], why=reason, by=by), NOT_TAKEN))
        assert said["data"]["why"] == "answered"
    author = "Ada Example"
    result(served.ask("assistant/refuse", proposal=one["proposal"], why=reason, by=author))
    assert answer(project) == {"overridden": reason, "overridden_by": author}
    assert on_disk(project) == was and offered(served, project) == []


# ------------------------------------------------------------------------------ asking for them


def test_what_is_asked_for_again_takes_the_place_of_what_was_held(
    served: Serve, project: Path
) -> None:
    with_edits(project, finding("r8-pe-02", AIM))
    one, = offered(served, project)
    again, = offered(served, project)
    assert refused(accepts(served, project, one), NOT_TAKEN)["data"]["why"] == "gone"
    result(accepts(served, project, again))


def test_an_answered_finding_and_a_wording_with_no_place_are_told_and_not_offered(
    served: Serve, project: Path
) -> None:
    with_edits(project, {**finding("r8-pe-02", AIM), "resolution": "Done otherwise."},
               finding("r8-pe-03", ("words of another paper", "other words"), LAST))  # fmt: skip
    one, = offered(served, project)
    assert one["passage"] == LAST[0]


@pytest.mark.parametrize("number", [99, "8", True, 0])
def test_a_round_that_is_not_there_is_an_error(number: Any, served: Serve, project: Path) -> None:
    said = refused(served.ask("review/suggestions", folder=str(project), round=number), INVALID)
    assert "round" in said["message"]


@pytest.mark.parametrize(
    "text, words",
    [
        ("One word. Two of a word.", "word"),
        ("a b a b a b", "b"),
        ("same line\nsame line\nsame line\n", "line"),
        ("sword word", "word"),
        ("twice twice", "twice"),
    ],
)
def test_what_is_quoted_is_there_once_and_begins_and_ends_with_a_word(
    text: str, words: str
) -> None:
    at = -1
    while (at := text.find(words, at + 1)) >= 0:
        first, last = suggested._once(text, at, at + len(words))
        assert first <= at and at + len(words) <= last
        assert text.count(text[first:last]) == 1
        assert first in (0, at) or text[first - 1] == " "
        assert last in (len(text), at + len(words)) or text[last] == " "


def test_a_wording_in_a_text_kept_outside_the_folder_is_told_and_not_offered(
    served: Serve, project: Path
) -> None:
    """Accepting it would be refused, as it is for a change the assistant proposes."""
    with_edits(project, finding("r8-pe-02", AIM))
    kept = project.parent / "elsewhere"
    (project / "manuscript").rename(kept)
    settings = yaml.safe_load((project / "paper.yaml").read_text(encoding="utf-8"))
    settings["paths"] = {**settings.get("paths", {}), "manuscript": kept.as_posix()}
    (project / "paper.yaml").write_text(yaml.safe_dump(settings), encoding="utf-8")
    assert offered(served, project) == []
    said = result(served.ask("review/suggestions", folder=str(project), round=ROUND))
    row, = said["suggestions"]["suggestions"]
    assert row["state"] == "stands"
    assert row["places"][0]["file"] == (kept / "main.md").as_posix()


def test_a_wording_in_a_file_that_a_script_writes_is_told_and_not_offered(
    served: Serve, project: Path
) -> None:
    """The next run of the script would write over it. The others are offered all the same."""
    supplement = next((project / "manuscript" / "supplementary").glob("*.md"))
    text = supplement.read_text(encoding="utf-8") + "\nEvery code was read by two of us.\n"
    supplement.write_text(text, encoding="utf-8")
    with_edits(project, finding("r8-pe-02", ("read by two of us", "read twice"), AIM))
    assert len(offered(served, project)) == 2
    name = supplement.relative_to(project).as_posix()
    (project / "analysis" / "table.py").write_text(
        f'Path("{name}").write_text(table)\n', encoding="utf-8")
    one, = offered(served, project)
    assert one["passage"] == AIM[0]
    said = result(served.ask("review/suggestions", folder=str(project), round=ROUND))
    assert [row["state"] for row in said["suggestions"]["suggestions"]] == ["stands", "stands"]


def test_a_paper_a_journal_sent_is_not_read_for_it(served: Serve, project: Path) -> None:
    with_edits(project, finding("r8-pe-02", AIM))
    one, = offered(served, project)
    mark(project)
    for said in (served.ask("review/suggestions", folder=str(project), round=ROUND),
                 accepts(served, project, one)):  # fmt: skip
        assert "somebody else's paper" in said["error"]["message"]
    assert AIM[0] in on_disk(project)


def test_a_paper_with_no_panel_has_none(served: Serve, project: Path) -> None:
    for path in (project / "review").glob("panel-*.yaml"):
        path.unlink()
    assert offered(served, project, round=None) == []
