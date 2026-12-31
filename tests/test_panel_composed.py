"""Who reads a round, said before it has run and written one reviewer at a time (`review --panel`,
`panel/composed.py`). What a round's panel is held to is G11's (`test_review.py`) and what a run
sends of it is the plan's (`test_review_plan.py`); here is what is said, what is written with
every other line kept, and what is refused before anything is."""

from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path

import pytest
import yaml

from manuscript_guard import record
from manuscript_guard.answering.points import PointRefusedError
from manuscript_guard.cli import main
from manuscript_guard.contracts._schema import ContractError, validate
from manuscript_guard.contracts.project import load_project
from manuscript_guard.gates import check_review
from manuscript_guard.panel.composed import BEFORE, FILE, STARTER, Change, change, composed
from manuscript_guard.panel.plan import STARTER_DESIGN_PANEL, STARTER_PANELS, make_plan
from manuscript_guard.text_files import TextChangedError

TODAY = date(2026, 12, 31)
ONE, TWO = "review/panel-1.yaml", "review/panel-2.yaml"

#: A panel as somebody leaves one: words of theirs between the reviewers and beside a key, one
#: reviewer whose keys are in another order, and one with readers of its own.
PANEL = """\
# Agreed on the phone.
schema: manuscript-guard/panel/1
round: 1
opened_on: 2026-12-01
rationale: A small cohort, so two readers.
reviewers:
  # The one that matters.
  - id: statistics
    role: Statistician
    remit: >-
      Whether the analysis
      fits the design.
    why: The results are numbers.   # Ada's words

  - remit: What a clinician would take away.
    id: clinic
    readers: [Ada Example, openai/model-a]
    # Ask Bo as well.
"""


@pytest.fixture
def paper(project: Path) -> Path:
    """The example with no round of its own."""
    import shutil

    shutil.rmtree(project / "review")
    return project


@pytest.fixture
def typed(paper: Path) -> Path:
    """The example with `PANEL` for its first round."""
    (paper / "review").mkdir()
    (paper / ONE).write_text(PANEL, encoding="utf-8", newline="\n")
    return paper


def loaded(root: Path):
    return load_project(root)[0]


def said(root: Path, capsys, *options: str) -> dict:
    """What `review --panel --json` prints, which `held_json.py` holds to its schema."""
    capsys.readouterr()
    assert main(["review", str(root), "--panel", "--json", *options]) == 0
    return json.loads(capsys.readouterr().out)


def refused(root: Path, capsys, *options: str) -> str:
    """Why `review` refuses these options, having printed nothing else and written nothing."""
    before = files_of(root)
    capsys.readouterr()
    assert main(["review", str(root), *options]) == 2
    out, err = capsys.readouterr()
    assert out == ""
    assert files_of(root) == before
    return err


def files_of(root: Path) -> dict[str, bytes]:
    held = (root / "review").rglob("*") if (root / "review").exists() else ()
    return {path.relative_to(root).as_posix(): path.read_bytes() for path in held
            if path.is_file()}  # fmt: skip


def file_reading(root: Path, name: str, number: int = 1, design: bool = False) -> None:
    """A file where a reading is kept. Whether it counts is G11's to say: it is somebody's."""
    where = root / "review" / ("design" if design else "") / f"round-{number}"
    where.mkdir(parents=True, exist_ok=True)
    (where / f"{name}.yaml").write_text("schema: x\n", encoding="utf-8")


def ids(panel: dict) -> list[str]:
    return [one["id"] for one in panel["reviewers"]]


# ------------------------------------------------------------------------------ what is said


def test_a_first_round_starts_from_the_engine_s_own_and_nothing_is_written(
    paper: Path, capsys
) -> None:
    panel = said(paper, capsys)
    assert ids(panel) == [one["id"] for one in STARTER_PANELS[1]]
    for one, own in zip(panel["reviewers"], STARTER_PANELS[1], strict=True):
        assert {key: one[key] for key in ("role", "remit", "why")} == {
            key: own[key] for key in ("role", "remit", "why")}  # fmt: skip
        assert (one["asked"], one["read"]) == ([{"reader": None, "read": False}], False)
    assert {key: panel[key] for key in ("round", "design", "file", "digest", "from", "before",
                                        "starts", "opened_on", "blinded", "changed")} == {
        "round": 1, "design": False, "file": ONE, "digest": None, "from": STARTER, "before": None,
        "starts": [STARTER], "opened_on": None, "blinded": False, "changed": None}  # fmt: skip
    assert not (paper / "review").exists()


def test_a_panel_that_is_written_is_said_as_it_is(typed: Path, capsys) -> None:
    file_reading(typed, "clinic.ada-example")
    panel = said(typed, capsys)
    assert panel["digest"] == hashlib.sha256(PANEL.encode()).hexdigest()
    assert (panel["from"], panel["starts"], panel["opened_on"]) == (FILE, [], "2026-12-01")
    assert panel["rationale"] == "A small cohort, so two readers."
    statistics, clinic = panel["reviewers"]
    assert statistics == {
        "id": "statistics", "role": "Statistician", "why": "The results are numbers.",
        "remit": "Whether the analysis fits the design.", "read": False,
        "asked": [{"reader": None, "read": False}]}  # fmt: skip
    assert clinic == {
        "id": "clinic", "role": None, "why": None, "remit": "What a clinician would take away.",
        "asked": [{"reader": "Ada Example", "read": True},
                  {"reader": "openai/model-a", "read": False}],
        "read": True}  # fmt: skip


def test_the_round_said_is_the_first_that_somebody_has_not_read(typed: Path, capsys) -> None:
    assert said(typed, capsys)["round"] == 1
    for name in ("statistics", "clinic.ada-example", "clinic.openai-model-a"):
        file_reading(typed, name)
    panel = said(typed, capsys)
    assert (panel["round"], panel["file"]) == (2, TWO)


def test_a_later_round_starts_from_the_engine_s_or_from_the_round_before(
    typed: Path, capsys
) -> None:
    second = said(typed, capsys, "--round", "2")
    # With nothing chosen, those that `review --run` would ask where nobody wrote a panel.
    assert (second["from"], second["starts"]) == (STARTER, [STARTER, BEFORE])
    assert ids(second) == [one["id"] for one in STARTER_PANELS[2]]
    again = said(typed, capsys, "--round", "2", "--from", BEFORE)
    assert (again["from"], again["before"], ids(again)) == (BEFORE, 1, ["statistics", "clinic"])
    assert [one["reader"] for one in again["reviewers"][1]["asked"]] == [
        "Ada Example", "openai/model-a"]  # fmt: skip
    assert not any(one["read"] for one in again["reviewers"])
    # And neither is shown the round before.
    assert second["blinded"] is again["blinded"] is True


def test_a_third_round_has_only_the_round_before_to_start_from(typed: Path, capsys) -> None:
    assert main(["review", str(typed), "--panel", "--round", "2", "--start"]) == 0
    third = said(typed, capsys, "--round", "3")
    assert (third["from"], third["before"], third["starts"]) == (BEFORE, 2, [BEFORE])
    assert ids(third) == [one["id"] for one in STARTER_PANELS[2]]
    assert "no panel to start from" in refused(typed, capsys, "--panel", "--round", "3", "--from",
                                               STARTER)  # fmt: skip


def test_with_nothing_chosen_a_run_asks_the_reviewers_that_are_said(paper: Path) -> None:
    """Where nobody writes the panel, `review --run` takes the engine's own: what is said of the
    round is those, or a person is shown one panel and another is sent."""
    settings = paper / "paper.yaml"
    settings.write_text(
        settings.read_text(encoding="utf-8")
        + "\nreview:\n  models: [test/model-a]\n  providers:\n    test:\n"
        "      base_url: https://test.invalid/v1\n      key_env: MANUSCRIPT_GUARD_TEST_KEY\n",
        encoding="utf-8", newline="\n",
    )  # fmt: skip
    for number in STARTER_PANELS:
        plan = make_plan(loaded(paper), round_number=number)
        if number > 1:
            change(loaded(paper), Change(), number=number - 1, today=TODAY)
        shown = composed(loaded(paper), number)
        assert list(plan.reviewers) == shown.document["reviewers"]


def test_a_person_at_a_terminal_is_told_who_reads_and_what_writes_it(paper: Path, capsys) -> None:
    capsys.readouterr()
    assert main(["review", str(paper), "--panel"]) == 0
    out = capsys.readouterr().out
    for one in STARTER_PANELS[1]:
        assert one["id"] in out
        assert one["remit"] in " ".join(out.split())
    assert f"{ONE} is not written yet" in out
    assert "--start" in out
    assert main(["review", str(paper), "--panel", "--start"]) == 0
    assert f"wrote {ONE}" in capsys.readouterr().out
    assert main(["review", str(paper), "--panel"]) == 0
    assert "--start" not in capsys.readouterr().out


# --------------------------------------------------------------------------- what is written


def test_a_panel_is_written_as_it_was_said_and_g11_then_asks_for_each_reading(
    paper: Path, capsys
) -> None:
    shown = said(paper, capsys)
    written = said(paper, capsys, "--start")
    data = (paper / ONE).read_bytes()
    assert written["changed"] is True
    assert (written["from"], written["digest"]) == (FILE, hashlib.sha256(data).hexdigest())
    assert written["reviewers"] == shown["reviewers"]
    document = yaml.safe_load(data)
    assert validate(document, "panel", paper / ONE).ok
    assert (document["round"], document["blinded"]) == (1, False)
    asked = [found.message for found in check_review(loaded(paper)).findings
             if found.code == "review-missing"]  # fmt: skip
    assert asked == [f"round 1: {one['id']} has not reported" for one in STARTER_PANELS[1]]
    assert "is there already" in refused(paper, capsys, "--panel", "--start")


def test_a_change_to_a_panel_that_is_not_written_writes_it_with_the_change(
    paper: Path, capsys
) -> None:
    said(paper, capsys, "--reviewer", "adversarial", "--read-by", "Bo Sample")
    document = yaml.safe_load((paper / ONE).read_text(encoding="utf-8"))
    assert document["reviewers"][-1] == {**STARTER_PANELS[1][-1], "readers": ["Bo Sample"]}
    assert document["reviewers"][:-1] == list(STARTER_PANELS[1][:-1])


@pytest.mark.parametrize("ends", ["\n", "\r\n"])
@pytest.mark.parametrize(
    ("asked", "was", "now"),
    [
        (Change("statistics", role="Biostatistician"),
         "    role: Statistician\n", "    role: Biostatistician\n"),
        (Change("statistics", remit="Whether the sample is enough."),
         "    remit: >-\n      Whether the analysis\n      fits the design.\n",
         "    remit: Whether the sample is enough.\n"),
        (Change("clinic", role="Clinician"),
         "    id: clinic\n", "    id: clinic\n    role: Clinician\n"),
        (Change("statistics", role=""), "    role: Statistician\n", ""),
        (Change("clinic", readers=("Ada Example",)),
         "    readers: [Ada Example, openai/model-a]\n", "    readers:\n      - Ada Example\n"),
        (Change("statistics", readers=("Cy Third", "mistral/model-b")),
         "    why: The results are numbers.   # Ada's words\n",
         "    why: The results are numbers.   # Ada's words\n"
         "    readers:\n      - Cy Third\n      - mistral/model-b\n"),
        (Change("ethics", remit="Whether consent is said."),
         "    readers: [Ada Example, openai/model-a]\n",
         "    readers: [Ada Example, openai/model-a]\n"
         "  - id: ethics\n    remit: Whether consent is said.\n"),
        (Change(rationale="Two readers, as agreed."),
         "rationale: A small cohort, so two readers.\n", "rationale: Two readers, as agreed.\n"),
        (Change(rationale=""), "rationale: A small cohort, so two readers.\n", ""),
    ],
)  # fmt: skip
def test_what_is_changed_is_its_own_lines_and_every_other_stays(
    typed: Path, asked: Change, was: str, now: str, ends: str
) -> None:
    (typed / ONE).write_bytes(PANEL.replace("\n", ends).encode())
    done = change(loaded(typed), asked, number=1, today=TODAY)
    assert PANEL.count(was) == 1
    assert (typed / ONE).read_bytes().decode() == PANEL.replace(was, now).replace("\n", ends)
    assert done.changed is True


#: A panel whose last words are a block, and whose file ends on them.
BLOCK = """\
schema: manuscript-guard/panel/1
round: 1
opened_on: 2026-12-01
reviewers:
  - id: statistics
    remit: Whether the analysis fits the design.
  - id: clinic
    remit: {mark}
      What a clinician
      would take away."""


@pytest.mark.parametrize("mark", [">", "|"])
@pytest.mark.parametrize("reviewer", ["statistics", "clinic"])
def test_a_block_that_ends_the_file_with_no_line_end_is_left(
    typed: Path, capsys, mark: str, reviewer: str
) -> None:
    """It was laid out again where its own reviewer was changed, and the change of any other was
    refused (review of #1366)."""
    held = BLOCK.format(mark=mark)
    (typed / ONE).write_text(held, encoding="utf-8", newline="\n")
    said(typed, capsys, "--round", "1", "--reviewer", reviewer, "--role", "Reader")
    of = f"  - id: {reviewer}\n"
    assert (typed / ONE).read_text(encoding="utf-8") == held.replace(
        of, of + "    role: Reader\n") + "\n"  # fmt: skip


def test_words_sent_back_as_they_were_shown_are_no_change(typed: Path, capsys) -> None:
    """A block's words are shown with the line end they have in the file."""
    (typed / ONE).write_text(BLOCK.format(mark="|") + "\n", encoding="utf-8", newline="\n")
    file_reading(typed, "clinic")
    shown = said(typed, capsys, "--round", "1")["reviewers"][1]["remit"]
    assert shown.endswith("\n")
    panel = said(typed, capsys, "--round", "1", "--reviewer", "clinic", "--remit", shown,
                 "--read-by", "Ada Example")  # fmt: skip
    assert panel["reviewers"][1]["asked"] == [{"reader": "Ada Example", "read": False}]
    assert "      What a clinician\n      would take away.\n" in (typed / ONE).read_text(
        encoding="utf-8")  # fmt: skip


@pytest.mark.parametrize("options", [
    ("--round", "2", "--from", "before"), ("--round", "1"),
    ("--reviewer", "statistics", "--role", "X"),
], ids=["the-round-after", "its-own", "a-change"])  # fmt: skip
def test_a_panel_under_a_name_no_run_reads_is_said(typed: Path, capsys, options) -> None:
    """The check takes `panel-01.yaml` for round 1, and a run looks for `panel-1.yaml`: a second
    panel was written beside it, and the round after ended in an error of the tool's."""
    (typed / ONE).rename(typed / "review" / "panel-01.yaml")
    why = refused(typed, capsys, "--panel", *options)
    assert "panel-01.yaml is the panel of round 1" in why and "name it panel-1.yaml" in why


def test_a_reviewer_is_taken_out_with_no_line_of_another(typed: Path) -> None:
    (typed / ONE).write_text(PANEL.replace("   # Ada's words", ""), encoding="utf-8")
    change(loaded(typed), Change("statistics", remove=True), number=1, today=TODAY)
    text = (typed / ONE).read_text(encoding="utf-8")
    assert "statistics" not in text
    left = PANEL.split("\n")
    del left[left.index("  - id: statistics"):left.index("  - remit: What a clinician would "
                                                         "take away.") - 1]  # fmt: skip
    assert text == "\n".join(left)


def test_what_is_there_already_is_not_written_again(typed: Path, capsys) -> None:
    panel = said(typed, capsys, "--reviewer", "statistics", "--role", " Statistician ")
    assert panel["changed"] is False
    assert (typed / ONE).read_text(encoding="utf-8") == PANEL


def test_a_later_round_is_written_from_the_round_before(typed: Path, capsys) -> None:
    said(typed, capsys, "--round", "2", "--from", BEFORE, "--reviewer", "clinic", "--read-by", "")
    document = yaml.safe_load((typed / TWO).read_text(encoding="utf-8"))
    assert (document["round"], document["blinded"], ids(document)) == (
        2, True, ["statistics", "clinic"])  # fmt: skip
    assert "readers" not in document["reviewers"][1]
    # What was said of the first round is not said of this one.
    assert "small cohort" not in document["rationale"]
    assert (typed / ONE).read_text(encoding="utf-8") == PANEL


def test_a_round_that_reads_the_plan_has_its_own_panel(paper: Path, capsys) -> None:
    shown = said(paper, capsys, "--design")
    assert (shown["file"], shown["design"]) == ("review/design/panel-1.yaml", True)
    assert ids(shown) == [one["id"] for one in STARTER_DESIGN_PANEL]
    said(paper, capsys, "--design", "--reviewer", "statistics", "--read-by", "Bo Sample")
    assert not (paper / ONE).exists()
    file_reading(paper, "statistics.bo-sample", design=True)
    assert "has been read" in refused(paper, capsys, "--panel", "--design", "--reviewer",
                                      "statistics", "--remove")  # fmt: skip
    # The engine has its own for the first of these rounds alone.
    assert said(paper, capsys, "--design", "--round", "2")["from"] == BEFORE


# ---------------------------------------------------------------------- what stays as it is


@pytest.mark.parametrize(
    "asked",
    [
        Change("clinic", remit="Something else."),
        Change("clinic", role="Clinician"),
        Change("clinic", why="A reason."),
        Change("clinic", remove=True),
        Change("clinic", readers=("openai/model-a",)),
        Change("clinic", readers=()),
    ],
)
def test_what_a_reader_was_asked_stays_once_they_have_read_it(typed: Path, asked: Change) -> None:
    """A reading answers the words it was given. Changed after it, the panel says that somebody
    read for what they were never asked; and a reader taken out leaves a reading nobody counts."""
    file_reading(typed, "clinic.ada-example")
    with pytest.raises(PointRefusedError, match="has been read|has read"):
        change(loaded(typed), asked, number=1, today=TODAY)
    assert (typed / ONE).read_text(encoding="utf-8") == PANEL


def test_who_has_not_read_yet_can_still_be_changed(typed: Path) -> None:
    file_reading(typed, "clinic.ada-example")
    change(loaded(typed), Change("clinic", readers=("Ada  example", "Bo Sample")), number=1,
           today=TODAY)  # fmt: skip
    readers = yaml.safe_load((typed / ONE).read_text(encoding="utf-8"))["reviewers"][1]["readers"]
    # A reader is known by the name its reading is filed under, however it is typed.
    assert readers == ["Ada  example", "Bo Sample"]


def test_a_note_beside_a_record_is_no_reading(typed: Path) -> None:
    file_reading(typed, "statistics.old")
    change(loaded(typed), Change("statistics", role="Reader"), number=1, today=TODAY)
    assert "role: Reader" in (typed / ONE).read_text(encoding="utf-8")


def test_a_remark_of_the_authors_is_not_taken_out(typed: Path) -> None:
    line = PANEL.split("\n").index("    why: The results are numbers.   # Ada's words") + 1
    for asked in (Change("statistics", why=""), Change("statistics", remove=True)):
        with pytest.raises(PointRefusedError, match=f"a comment on line {line} of the file"):
            change(loaded(typed), asked, number=1, today=TODAY)
    # Its words are changed all the same, and the remark stays beside the new ones.
    change(loaded(typed), Change("statistics", why="They are few."), number=1, today=TODAY)
    text = (typed / ONE).read_text(encoding="utf-8")
    assert "    why: They are few.   # Ada's words\n" in text


# ------------------------------------------------------------------------- what is refused


@pytest.mark.parametrize(
    ("asked", "why"),
    [
        (Change("ethics", role="Ethicist"), "what ethics looks at"),
        (Change("statistics", remit="  "), "what statistics looks at"),
        (Change("Ethics", remit="Consent."), "small letters"),
        (Change("ethics", remove=True), "ethics is not on"),
        (Change("clinic", readers=("Ada Example", "...")), "a letter or a digit"),
        (Change("clinic", readers=("Ada Example", "ada-example")), "one file"),
        (Change("clinic", readers=("Ada Example", "")), "a letter or a digit"),
        (Change("clinic", readers=("a" * 300,)), "shorter"),
        (Change("clinic", role="One" + chr(0x85) + "two"), "a character"),
        (Change(" ", remit="Consent."), "which reviewer"),
    ],
)
def test_a_change_that_g11_would_refuse_is_not_written(
    typed: Path, asked: Change, why: str
) -> None:
    with pytest.raises(PointRefusedError, match=why):
        change(loaded(typed), asked, number=1, today=TODAY)
    assert (typed / ONE).read_text(encoding="utf-8") == PANEL
    # Nor in a round that has no panel yet, which stays with none.
    with pytest.raises(PointRefusedError, match=why):
        change(loaded(typed), asked, number=2, start=BEFORE, today=TODAY)
    assert not (typed / TWO).exists()


def test_a_panel_keeps_one_reviewer_at_least(typed: Path) -> None:
    (typed / ONE).write_text(PANEL.replace("   # Ada's words", ""), encoding="utf-8")
    change(loaded(typed), Change("statistics", remove=True), number=1, today=TODAY)
    with pytest.raises(PointRefusedError, match="nobody would read"):
        change(loaded(typed), Change("clinic", remove=True), number=1, today=TODAY)


def test_a_panel_that_changed_since_it_was_shown_is_not_written_over(typed: Path, capsys) -> None:
    digest = said(typed, capsys)["digest"]
    (typed / ONE).write_text(PANEL + "# A word more.\n", encoding="utf-8", newline="\n")
    asked = Change("statistics", role="Reader")
    with pytest.raises(TextChangedError):
        change(loaded(typed), asked, number=1, digest=digest, today=TODAY)
    # Nor one that somebody wrote where none was shown, nor is one written that is there no more.
    with pytest.raises(TextChangedError):
        change(loaded(typed), asked, number=1, digest="none", today=TODAY)
    (typed / ONE).unlink()
    with pytest.raises(TextChangedError):
        change(loaded(typed), asked, number=1, digest=digest, today=TODAY)
    assert not (typed / ONE).exists()
    assert change(loaded(typed), Change("statistics", role="Reader"), number=1, digest="none",
                  today=TODAY).changed  # fmt: skip


@pytest.mark.parametrize(
    "text",
    [
        "reviewers: [\n",
        "schema: manuscript-guard/panel/1\nround: 1\nopened_on: 2026-12-01\nreviewers: []\n",
        PANEL.replace("id: clinic", "id: statistics"),
    ],
)
def test_a_panel_that_cannot_be_read_is_said_and_not_written(typed: Path, text: str) -> None:
    (typed / ONE).write_text(text, encoding="utf-8", newline="\n")
    role = Change("statistics", role="Reader")
    for ask in (lambda: composed(loaded(typed), 1), lambda: change(loaded(typed), role, number=1),
                lambda: composed(loaded(typed), 2, start=BEFORE)):  # fmt: skip
        with pytest.raises(ContractError, match="panel-1"):
            ask()
    assert (typed / ONE).read_text(encoding="utf-8") == text


def test_a_round_far_after_the_last_is_a_slip(typed: Path, capsys) -> None:
    assert "the next is round 2" in refused(typed, capsys, "--panel", "--round", "12")


@pytest.mark.parametrize(
    "layout",
    [
        PANEL.replace("""  - remit: What a clinician would take away.
    id: clinic
    readers: [Ada Example, openai/model-a]
""", "  - {id: clinic, remit: What a clinician would take away.}\n"),
        PANEL.replace("  - remit: What a clinician", "  - remit: &what What a clinician")
        .replace("    id: clinic\n", "    id: clinic\n    why: *what\n"),
    ],
)  # fmt: skip
def test_a_layout_that_one_change_cannot_leave_alone_is_refused(typed: Path, layout: str) -> None:
    (typed / ONE).write_text(layout, encoding="utf-8", newline="\n")
    with pytest.raises(ContractError):
        change(loaded(typed), Change("clinic", role="Clinician"), number=1, today=TODAY)
    assert (typed / ONE).read_text(encoding="utf-8") == layout


def test_a_panel_that_a_run_is_writing_is_waited_for(typed: Path, monkeypatch, capsys) -> None:
    """`review --run` and `review --record` write the panel too, one at a time."""
    monkeypatch.setattr(record, "LOCK_WAIT_SECONDS", 0.1)
    lock = typed / f"{ONE}.lock"
    lock.write_text("", encoding="utf-8")
    assert "is being written" in refused(typed, capsys, "--panel", "--reviewer", "statistics",
                                         "--role", "Reader")  # fmt: skip
    lock.unlink()
    assert main(["review", str(typed), "--panel", "--reviewer", "statistics", "--role", "X"]) == 0
    assert not lock.exists()


@pytest.mark.parametrize(
    ("options", "why"),
    [
        (["--start"], "--panel"),
        (["--reviewer", "statistics", "--role", "x"], "--panel"),
        (["--read-by", "Ada"], "--panel"),
        (["--panel", "--role", "x"], "--reviewer"),
        (["--panel", "--remit", "x"], "--reviewer"),
        (["--panel", "--remove"], "--reviewer"),
        (["--panel", "--reviewer", "statistics"], "what to change"),
        (["--panel", "--reviewer", "statistics", "--remove", "--role", "x"], "--remove"),
        (["--panel", "--start", "--reviewer", "statistics", "--role", "x"], "--start"),
        (["--panel", "--panel-digest", "none"], "--panel-digest"),
        (["--panel", "--run"], "--run"),
        (["--panel", "--record", "statistics", "--verdict", "pass"], "--record"),
        (["--panel", "--seal", "statistics"], "--seal"),
        (["--panel", "--answer", "r1", "--in", "a.yaml", "--take-back"], "--answer"),
        (["--panel", "--submission"], "--submission"),
        (["--panel", "--digest"], "--digest"),
        (["--panel", "--from", STARTER], "is there already"),
    ],
)
def test_options_that_do_not_go_together_are_refused(
    typed: Path, capsys, options: list[str], why: str
) -> None:
    assert why in refused(typed, capsys, *options)
