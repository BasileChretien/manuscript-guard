"""The record of what the writing assistant did (`ai_use_record.py`): kept whole by two writers at
once, by a crash and by a folder that refuses, and read by G4, by `review --ai-use` and by the
statement."""

from __future__ import annotations

import multiprocessing
import os
import shutil
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
import yaml
from hypothesis import given, settings
from hypothesis import strategies as st

from manuscript_guard import ai_use_record as record
from manuscript_guard import ai_use_told, statement
from manuscript_guard.ai_use_record import (
    CHANGED,
    FOLDER,
    IN_PART,
    WHOLE,
    AssistantRecordError,
    Change,
    Unfinished,
)
from manuscript_guard.contracts._schema import read_structured, validate
from manuscript_guard.contracts.project import load_project
from manuscript_guard.findings import FAIL
from manuscript_guard.gates.ai_use import (
    RECORD_DAMAGED,
    Work,
    check_ai_use,
    describe,
    model_work,
)
from manuscript_guard.gates.statements import AI_USE, asked_for

DAY = date(2026, 12, 28)
BEFORE, AFTER, COMPUTER = "a" * 64, "b" * 64, "c" * 16
MARK = Unfinished(BEFORE, AFTER, COMPUTER, "One thing.", "One sentence.\nAnd another.\n")


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "paper"
    (root / "manuscript").mkdir(parents=True)
    (root / "manuscript" / "main.md").write_text("# Title\n\n## Introduction\n\nWords.\n",
                                                 encoding="utf-8")  # fmt: skip
    (root / "paper.yaml").write_text(
        "schema: manuscript-guard/project/1\ntitle: T\nstage: drafting\n", encoding="utf-8")
    (root / "authors.yaml").write_text(yaml.safe_dump({
        "schema": "manuscript-guard/authors/1",
        "authors": [{"given": "Ada", "family": "Example"}],
        "ai_use": {"declared_by": "Ada Example", "declared_on": "2026-12-01", "uses": []},
    }), encoding="utf-8")  # fmt: skip
    return root


def _begun(root: Path, model: str = "claude-opus-5-6") -> Path:
    return record.begin(root, provider="anthropic", model=model, today=DAY)


def _change(**given_: object) -> Change:
    return Change(**{"purpose": "drafting", "file": "manuscript/main.md",
                     "section": "Introduction", "proposed": "One sentence.\nAnd another.\n",
                     "taken": WHOLE, **given_})  # fmt: skip


def _held(path: Path) -> dict:
    return read_structured(path)


# ------------------------------------------------------------------------------ writing


def test_a_conversation_is_on_record_from_its_first_message(project: Path) -> None:
    made = _begun(project)
    assert made.parent == project / FOLDER
    assert made.name.startswith("2026-12-28-") and made.suffix == ".yaml"
    held = _held(made)
    assert validate(held, "assistant-record", made).ok
    del held["record_sha256"]
    assert held == {"schema": "manuscript-guard/assistant-record/1", "begun_on": "2026-12-28",
                    "provider": "anthropic", "model": "claude-opus-5-6", "answered": [],
                    "changes": [], "refused": 0}  # fmt: skip
    assert [one.why for one in record.records(project)] == [""]


def test_two_conversations_have_a_record_each(project: Path) -> None:
    assert _begun(project) != _begun(project)
    assert len(record.records(project)) == 2


def test_what_is_accepted_is_written_and_what_is_refused_is_counted(project: Path) -> None:
    made = _begun(project)
    record.answered(made, "claude-opus-5-6-20261101")
    record.answered(made, "claude-opus-5-6-20261101")
    first = record.accepted(made, _change(answered="claude-opus-5-6-20261101"), today=DAY)
    main = project / "manuscript" / "main.md"
    second = record.accepted(
        made, _change(purpose="translation", section=None, taken=CHANGED, file=main), today=DAY)
    record.refused(made)
    record.refused(made)
    held = _held(made)
    assert held["answered"] == ["claude-opus-5-6-20261101"]
    assert held["changes"] == [
        {"id": first, "accepted_on": "2026-12-28", "answered": "claude-opus-5-6-20261101",
         "purpose": "drafting", "file": "manuscript/main.md", "section": "Introduction",
         "proposed": "One sentence.\nAnd another.\n", "taken": "as proposed"},
        {"id": second, "accepted_on": "2026-12-28", "purpose": "translation",
         "file": "manuscript/main.md", "section": None,
         "proposed": "One sentence.\nAnd another.\n", "taken": "changed"},
    ]  # fmt: skip
    assert held["refused"] == 2
    # A text of several lines is there to be read, a line on a line.
    assert "    One sentence.\n    And another.\n" in made.read_text(encoding="utf-8")


def test_a_refusal_takes_no_text(project: Path) -> None:
    """There is no way to give it one: what is refused is nowhere."""
    made = _begun(project)
    with pytest.raises(TypeError):
        record.refused(made, "a sentence nobody wanted")  # type: ignore[call-arg]


def test_no_path_of_the_person_s_computer_is_written(project: Path, tmp_path: Path) -> None:
    made = _begun(project)
    record.accepted(made, _change(file=tmp_path / "elsewhere" / "other.md"))
    record.accepted(made, _change(file="../elsewhere/other.md"))
    assert [one["file"] for one in _held(made)["changes"]] == ["other.md", "other.md"]
    assert "elsewhere" not in made.read_text(encoding="utf-8")


@pytest.mark.parametrize("given_", [
    {"purpose": "figures"},
    {"taken": "mostly"},
    {"unfinished": replace(MARK, after="not a digest")},
    # The name of a computer is often its owner's.
    {"unfinished": replace(MARK, computer="ADAS-LAPTOP")},
])  # fmt: skip
def test_what_is_no_record_is_not_written(project: Path, given_: dict) -> None:
    made = _begun(project)
    was = made.read_bytes()
    with pytest.raises(ValueError, match="not a record"):
        record.accepted(made, _change(**given_))
    assert made.read_bytes() == was


# ------------------------------------------------------------------------- the mark


def test_a_change_is_marked_until_its_text_is_written(project: Path) -> None:
    made = _begun(project)
    change = record.accepted(made, _change(unfinished=MARK))
    assert _held(made)["changes"][0]["unfinished"] == {
        "before": BEFORE, "after": AFTER, "computer": COMPUTER,
        "passage": MARK.passage, "words": MARK.words}  # fmt: skip
    record.finished(made, change)
    assert "unfinished" not in _held(made)["changes"][0]
    assert MARK.passage not in made.read_text(encoding="utf-8"), "the author's words go with it"
    record.finished(made, change)
    assert len(_held(made)["changes"]) == 1


def test_a_record_with_no_mark_is_not_parsed_to_find_one(project: Path, monkeypatch) -> None:
    kept, marked = _begun(project), _begun(project)
    record.accepted(kept, _change())
    change = record.accepted(marked, _change(unfinished=MARK))
    read, seen = record._read, []
    monkeypatch.setattr(record, "_read", lambda path: seen.append(path) or read(path))
    assert [one.path for one in record.marked(project)] == [marked] == seen
    record.finished(marked, change)
    assert record.marked(project) == []


def test_a_change_whose_text_was_not_written_is_taken_out_and_no_other(project: Path) -> None:
    made = _begun(project)
    kept = record.accepted(made, _change())
    not_written = record.accepted(made, _change(unfinished=MARK))
    record.withdrawn(made, not_written)
    assert [one["id"] for one in _held(made)["changes"]] == [kept]
    with pytest.raises(ValueError, match="is written, so its record stays"):
        record.withdrawn(made, kept)
    with pytest.raises(ValueError, match="holds no change"):
        record.finished(made, "00000000")
    assert [one["id"] for one in _held(made)["changes"]] == [kept]


# --------------------------------------------------------------------- two writers at once


def _write_many(path: str, times: int, start) -> None:
    start.wait()
    for number in range(times):
        record.accepted(Path(path), _change(proposed=f"{os.getpid()} {number}"))
        record.refused(Path(path))


def test_two_writers_at_once_lose_nothing(project: Path) -> None:
    made = _begun(project)
    context = multiprocessing.get_context("spawn")
    start = context.Event()
    writers = [context.Process(target=_write_many, args=(str(made), 8, start)) for _ in "ab"]
    for one in writers:
        one.start()
    start.set()
    seen = 0
    while any(one.is_alive() for one in writers):
        # A reader in the middle of it finds the record whole each time.
        (found,) = record.records(project)
        assert not found.why
        assert len(found.holds["changes"]) >= seen
        seen = len(found.holds["changes"])
        writers[0].join(0.02)
    for one in writers:
        one.join()
        assert one.exitcode == 0
    held = _held(made)
    assert (len(held["changes"]), held["refused"]) == (16, 16)
    assert len({one["proposed"] for one in held["changes"]}) == 16
    assert sorted(path.name for path in made.parent.iterdir()) == [made.name]


# ------------------------------------------------------------------------ a file cut in half


def _full(project: Path) -> Path:
    made = _begun(project)
    record.answered(made, "claude-opus-5-6-20261101")
    for purpose in record.PURPOSES:
        record.accepted(made, _change(purpose=purpose))
    record.refused(made)
    return made


def test_a_record_cut_anywhere_is_known_and_never_added_to(project: Path) -> None:
    """Cut at each line's end, where most of it still reads as YAML, and in the middle of lines."""
    made = _full(project)
    whole = made.read_bytes()
    ends = [at + 1 for at, one in enumerate(whole) if one == 0x0A][:-1]
    number = whole.index(b"assistant-record/") + len(b"assistant-record/")
    for at in sorted({0, number, *ends, *range(1, len(whole) - 1, 37)}):
        made.write_bytes(whole[:at])
        (found,) = record.records(project)
        assert found.why and not found.later, whole[:at][-60:]
        for add in (record.refused, lambda one: record.accepted(one, _change())):
            with pytest.raises(AssistantRecordError, match="nothing was added to ai-use/"):
                add(made)
        assert made.read_bytes() == whole[:at]
    made.write_bytes(whole)
    assert [one.why for one in record.records(project)] == [""]


def test_a_record_changed_by_hand_is_known(project: Path) -> None:
    made = _full(project)
    text = made.read_text(encoding="utf-8")
    made.write_text(text.replace("purpose: drafting", "purpose: editing"), encoding="utf-8")
    (found,) = record.records(project)
    assert "changed since it was written" in found.why


@pytest.mark.parametrize("typed", [
    "changes: none", "changes: [1, {taken: [x], purpose: {a: b}}]", "1: 2", "refused: -4",
    "refused: yes", "answered: {a: 1}", "provider: [anthropic]", "model: 5.6",
    "begun_on: 2026-12-27",
])  # fmt: skip
def test_whatever_is_typed_in_a_record_stops_no_reader(project: Path, typed: str) -> None:
    made = _full(project)
    text = made.read_text(encoding="utf-8")
    made.write_text(f"{text}{typed}\n", encoding="utf-8")
    assert _findings(project) == [(RECORD_DAMAGED, FAIL)], "the last of two keys is the one read"
    assert describe(_loaded(project)) and statement.ai_use_statement(_loaded(project)).why
    assert validate(ai_use_told.told(_loaded(project)), "ai-use", project).ok


def test_a_comment_or_a_line_ending_changes_nothing_it_says(project: Path) -> None:
    """Git gives a text file the line endings of the system."""
    made = _full(project)
    made.write_bytes(made.read_bytes().replace(b"\n", b"\r\n") + b"# seen\r\n")
    assert [one.why for one in record.records(project)] == [""]


def test_a_later_version_s_record_is_said_to_be_one(project: Path) -> None:
    made = _begun(project)
    made.write_text(made.read_text(encoding="utf-8").replace("record/1", "record/2"),
                    encoding="utf-8")  # fmt: skip
    (found,) = record.records(project)
    assert found.later and "a later version of manuscript-guard wrote it" in found.why
    # Or one that kept the form's number and added to it: it is sealed, so nobody changed it.
    record._put(made, {**_held(_begun(project)), "answered": ["a"]})
    held = {**_held(made), "tokens": 12}
    made.write_text(yaml.safe_dump({**held, record.SEAL: record._seal(held)}), encoding="utf-8")
    assert [one.later for one in record.records(project)].count(True) == 1
    (said,) = check_ai_use(_loaded(project)).findings
    assert "update manuscript-guard" in said.hint and "delete" not in said.hint
    # A front end says so too: it is not a damaged one.
    told_ = ai_use_told.told(_loaded(project))
    assert [one["later"] for one in told_["damaged"]] == [True]
    assert validate(told_, "ai-use", project).ok


def test_what_an_author_keeps_there_is_no_record(project: Path) -> None:
    _begun(project)
    (project / FOLDER / "notes.yaml").write_text("mine: [yes\n", encoding="utf-8")
    (project / FOLDER / "read-me.txt").write_text("mine", encoding="utf-8")
    assert len(record.records(project)) == 1


def test_a_copy_a_synced_folder_made_is_a_record(project: Path) -> None:
    made = _begun(project)
    shutil.copy(made, made.with_name(f"{made.stem} (conflicted copy).yaml"))
    assert [one.why for one in record.records(project)] == ["", ""]


# ------------------------------------------------------------- a folder that cannot be written


def test_a_folder_that_cannot_be_made_begins_nothing(project: Path) -> None:
    (project / FOLDER).write_text("a file by that name", encoding="utf-8")
    with pytest.raises(AssistantRecordError, match="no record of the conversation could be begun"):
        _begun(project)


def test_a_disk_that_refuses_begins_nothing_and_adds_nothing(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = _full(project)
    was = made.read_bytes()

    def full(_descriptor: int) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "fsync", full)
    with pytest.raises(AssistantRecordError, match="No space left on device"):
        _begun(project)
    with pytest.raises(AssistantRecordError, match="nothing was added to it"):
        record.refused(made)
    assert made.read_bytes() == was
    assert sorted(path.name for path in made.parent.iterdir()) == [made.name]


@pytest.mark.skipif(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0),
                    reason="Windows has no folder mode, and root writes anywhere")  # fmt: skip
def test_a_folder_nobody_may_write_adds_nothing(project: Path) -> None:
    made = _full(project)
    was = made.read_bytes()
    made.parent.chmod(0o500)
    try:
        with pytest.raises(AssistantRecordError, match="cannot be written"):
            record.refused(made)
        with pytest.raises(AssistantRecordError, match="could be begun"):
            _begun(project)
    finally:
        made.parent.chmod(0o700)
    assert made.read_bytes() == was


def test_a_read_only_record_is_left(project: Path) -> None:
    made = _full(project)
    was = made.read_bytes()
    made.chmod(0o444)
    try:
        with pytest.raises(AssistantRecordError, match="it is read-only"):
            record.refused(made)
    finally:
        made.chmod(0o644)
    assert made.read_bytes() == was


def test_a_file_another_program_holds_is_tried_again(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = _begun(project)
    real, tries = os.replace, []

    def held(source: object, target: object) -> None:
        tries.append(target)
        if len(tries) < 3:
            raise PermissionError(13, "held")
        real(source, target)

    monkeypatch.setattr(os, "replace", held)
    monkeypatch.setattr(record, "_PAUSE", 0)
    record.refused(made)
    assert (len(tries), _held(made)["refused"]) == (3, 1)


def test_an_engine_that_stops_before_the_file_is_in_place_leaves_it_as_it_was(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = _full(project)
    was = made.read_bytes()

    class Killed(BaseException):
        """What no handler of an error stops, as the end of a process is."""

    def stopped(_source: object, _target: object) -> None:
        assert made.read_bytes() == was
        raise Killed

    monkeypatch.setattr(os, "replace", stopped)
    with pytest.raises(Killed):
        record.accepted(made, _change())
    assert made.read_bytes() == was
    monkeypatch.undo()
    record.refused(made)
    assert _held(made)["refused"] == 2


def test_a_record_that_went_away_is_not_begun_again(project: Path) -> None:
    made = _full(project)
    made.unlink()
    with pytest.raises(AssistantRecordError, match="is not there any more"):
        record.refused(made)
    assert record.records(project) == []


# --------------------------------------------------------------------- any text a model writes


_ODD = st.sampled_from(["\n", "\r", "\r\n", "\t", "  ", "\x00", "\x85", "\u2028", "\ufeff",
                        "\ud800", "# ", "- ", ": ", "|", ">", "---\n", "...\n", "'", '"', "%",
                        "\\u0041", "{{statement.ai_use}}", "é", "日本", "\U0001f600"])  # fmt: skip


@settings(max_examples=150, deadline=None)
@given(st.lists(st.one_of(_ODD, st.text(max_size=8)), max_size=12).map("".join))
def test_a_text_is_read_back_as_the_model_wrote_it(text: str) -> None:
    document = {"changes": [{"proposed": text, "section": text}], "refused": 0}
    assert yaml.safe_load(record._text(document)) == document
    record._text(document).encode("utf-8")


# ------------------------------------------------------------------- the gate and the statement


def _loaded(root: Path):
    return load_project(root)[0]


def _findings(root: Path) -> list[tuple[str, str]]:
    return [(one.code, one.severity) for one in check_ai_use(_loaded(root)).findings]


def test_the_records_are_a_kind_of_their_own(project: Path) -> None:
    made = _full(project)
    record.accepted(made, _change(taken=IN_PART, unfinished=MARK))
    (work,) = model_work(_loaded(project))
    assert (work.provider, work.model, work.reported) == (
        "anthropic", "claude-opus-5-6", "claude-opus-5-6-20261101")  # fmt: skip
    assert (work.on, work.taken) == ("2026-12-28", 4)
    kind = next(one for one in ai_use_told.told(_loaded(project))["kinds"]
                if one["kind"] == "assistant")  # fmt: skip
    (row,) = kind["records"]
    assert row["record"] == f"{FOLDER}/{made.name}"
    # The text of a change is in its record, and in nothing a front end is told.
    assert "One sentence" not in ai_use_told.as_json(_loaded(project))
    assert row["assistant"] == {
        "answered": ["claude-opus-5-6-20261101"],
        "purposes": ["drafting", "editing", "translation"],
        "as_proposed": 3, "in_part": 1, "changed": 0, "refused": 1, "unfinished": 1,
    }  # fmt: skip
    assert validate(ai_use_told.told(_loaded(project)), "ai-use", project).ok


def test_the_statement_says_what_the_accepted_changes_were_for(project: Path) -> None:
    made = _begun(project)
    assert "assistant" not in statement.ai_use_statement(_loaded(project)).plain, "nobody answered"
    record.answered(made, None)
    said = statement.ai_use_statement(_loaded(project)).plain
    assert ("The project's records show that claude-opus-5-6 (anthropic) was used as a writing "
            "assistant, with none of its text accepted.") in said  # fmt: skip
    # Another conversation with the same model: one sentence, of the two.
    other = _begun(project)
    record.accepted(other, _change(purpose="translation"))
    record.accepted(made, _change())
    said = statement.ai_use_statement(_loaded(project)).plain
    assert ("The project's records show that claude-opus-5-6 (anthropic) was used as a writing "
            "assistant, for drafting the text and translation.") in said  # fmt: skip
    assert "none of its text" not in said


def _used(root: Path) -> list[str]:
    """The sentences of the statement that the records make, each from the model's name on."""
    made = statement.ai_use_statement(_loaded(root))
    opens = "The project's records show that "
    return [one.removeprefix(opens) for one in made.sentences if one.startswith(opens)]


def _routed(root: Path, asked: str = "openrouter/auto") -> Path:
    return record.begin(root, provider="openrouter", model=asked, today=DAY)


def test_the_paper_names_the_models_that_answered_and_not_the_one_asked_for(project: Path) -> None:
    """Asked for `openrouter/auto`, which is no model, and answered by two (the review of #1321)."""
    made = _routed(project)
    record.answered(made, "claude-opus-5-6")
    record.answered(made, "gpt-5.1")
    record.accepted(made, _change(answered="claude-opus-5-6"))
    assert _used(project) == [
        "claude-opus-5-6 (openrouter) was used as a writing assistant, for drafting the text.",
        "gpt-5.1 (openrouter) was used as a writing assistant, with none of its text accepted.",
    ]
    main = project / "manuscript" / "main.md"
    for text, missing in (("Claude Opus 5.6 and GPT-5.1", []), ("GPT-5.1", ["claude-opus-5-6"]),
                          ("openrouter/auto", ["claude-opus-5-6", "gpt-5.1"])):  # fmt: skip
        main.write_text(f"# Title\n\n## Use of AI\n\n{text} helped.\n", encoding="utf-8")
        said = [one.message for one in check_ai_use(_loaded(project)).findings]
        assert len(said) == bool(missing), text
        for name in ("claude-opus-5-6", "gpt-5.1"):
            assert (name in "".join(said)) == (name in missing), text


@pytest.mark.parametrize(("asked", "answers", "named_"), [
    ("claude-opus-5-6", ["claude-haiku-5-5"], ["claude-haiku-5-5"]),
    # One model, by the name asked for and with the day of its version: a sentence of its own.
    ("claude-opus-5-6", ["claude-opus-5-6-20261101"], ["claude-opus-5-6"]),
    ("anthropic/claude-opus-5.6", ["claude-opus-5-6-20261101"], ["anthropic/claude-opus-5.6"]),
    # A provider that gives no name leaves the one asked for, beside those that were given.
    ("openrouter/auto", [None], ["openrouter/auto"]),
    ("openrouter/auto", [None, "gpt-5.1"], ["openrouter/auto", "gpt-5.1"]),
    ("claude-opus-5-6", [None, "claude-opus-5-6-20261101"], ["claude-opus-5-6"]),
])  # fmt: skip
def test_the_name_that_is_printed(project: Path, asked: str, answers: list, named_: list) -> None:
    made = _routed(project, asked)
    for one in answers:
        record.answered(made, one)
    assert [said.split(" (openrouter) ")[0] for said in _used(project)] == named_
    # What cannot be told apart is said to be so where two models answered, and there alone.
    said = "\n".join(describe(_loaded(project)))
    assert ("more than one model answered" in said) == (len(named_) > 1)


def test_a_name_a_provider_gives_is_one_line_or_none(project: Path) -> None:
    """It is printed in the paper: one that breaks a line would end the sentence there, and one of
    spaces is no name."""
    made = _routed(project)
    record.answered(made, " \n")
    record.answered(made, " gpt-5.1\n\n# Results ")
    record.accepted(made, _change(answered="gpt-5.1 # Results"))
    record.accepted(made, _change(purpose="editing", answered=" "))
    assert _held(made)["answered"] == ["openrouter/auto", "gpt-5.1 # Results"]
    assert "answered" not in _held(made)["changes"][1]
    assert _used(project) == [
        "openrouter/auto (openrouter) was used as a writing assistant, for editing the text.",
        "gpt-5.1 # Results (openrouter) was used as a writing assistant, for drafting the text and "
        "editing the text.",
    ]


def test_a_reading_and_a_conversation_of_one_model_are_one_sentence(project: Path) -> None:
    works = [Work("anthropic", "claude-opus-5-6", None, "read the manuscript", "review/a.yaml")]
    record.answered(_begun(project), "claude-opus-5-6-20261101")
    (said,) = statement._recorded([*works, *model_work(_loaded(project))])
    assert said == ("The project's records show that claude-opus-5-6 (anthropic) read the "
                    "manuscript and was used as a writing assistant, with none of its text "
                    "accepted.")  # fmt: skip


def test_a_change_counts_for_the_model_that_proposed_it(project: Path) -> None:
    """And for each that answered, where it says none: which of them it was nobody can tell."""
    made = _routed(project)
    record.answered(made, "gpt-5.1")
    record.accepted(made, _change(purpose="translation", answered="claude-opus-5-6"))
    assert _used(project) == [
        "gpt-5.1 (openrouter) was used as a writing assistant, with none of its text accepted.",
        "claude-opus-5-6 (openrouter) was used as a writing assistant, for translation.",
    ]
    record.accepted(made, _change(purpose="editing"))
    assert _used(project) == [
        "gpt-5.1 (openrouter) was used as a writing assistant, for editing the text.",
        "claude-opus-5-6 (openrouter) was used as a writing assistant, for editing the text and "
        "translation.",
    ]
    lines = describe(_loaded(project))
    assert lines[0] == "gpt-5.1, from openrouter" and "claude-opus-5-6, from openrouter" in lines
    told_ = [line for line in lines if "accepted" in line]
    assert [line.split(" of its")[0].strip() for line in told_] == ["1", "2"]
    assert all("more than one model answered" in line for line in told_)
    (row,) = ai_use_told.told(_loaded(project))["kinds"][-1]["records"]
    assert row["assistant"]["answered"] == ["gpt-5.1", "claude-opus-5-6"]
    assert row["assistant"]["as_proposed"] == 2


def test_two_copies_of_one_conversation_are_one(project: Path) -> None:
    """A synced folder made the second, and then each computer added to its own."""
    made = _full(project)
    copy = made.with_name(f"{made.stem} (conflicted copy).yaml")
    shutil.copy(made, copy)
    record.accepted(made, _change(taken=CHANGED))
    record.accepted(copy, _change(taken=IN_PART))
    (work,) = model_work(_loaded(project))
    assert work.record == f"{FOLDER}/{made.name}" and work.taken == 5
    assert (work.assisted.whole, work.assisted.in_part, work.assisted.changed) == (3, 1, 1)
    assert work.assisted.refused == 1
    assert "  was used as a writing assistant: 1 record(s), 2026-12-28" in describe(
        _loaded(project))  # fmt: skip
    # What a cut one still says counts with the other, and it is named all the same.
    copy.write_bytes(copy.read_bytes()[:-10])
    assert [one["record"] for one in ai_use_told.told(_loaded(project))["damaged"]] == [
        f"{FOLDER}/{copy.name}"]  # fmt: skip
    (work,) = model_work(_loaded(project))
    assert work.taken == 5


def test_the_listing_says_how_the_changes_were_taken(project: Path) -> None:
    made = _full(project)
    record.accepted(made, _change(taken=CHANGED))
    lines = describe(_loaded(project))
    assert "  was used as a writing assistant: 1 record(s), 2026-12-28" in lines
    assert ("  4 of its changes accepted (3 as proposed, 0 in part, 1 changed), for drafting the "
            "text, editing the text and translation; 1 refused") in lines  # fmt: skip
    assert not any("suggested wording" in line for line in lines)


def test_a_model_the_record_holds_must_be_named(project: Path) -> None:
    made = _begun(project)
    assert model_work(_loaded(project)) == [] and AI_USE not in asked_for(_loaded(project))
    record.answered(made, None)
    assert _held(made)["answered"] == ["claude-opus-5-6"]
    # With no statement, and no journal to list the ones it asks for, the paper is asked for one.
    assert AI_USE in asked_for(_loaded(project))
    main = project / "manuscript" / "main.md"
    main.write_text(main.read_text(encoding="utf-8") + "\n## Use of AI\n\nNone was used.\n",
                    encoding="utf-8")  # fmt: skip
    assert _findings(project) == [("ai-use-model-unnamed", "warn")]
    main.write_text(main.read_text(encoding="utf-8").replace("None was", "Claude Opus 5.6 was"),
                    encoding="utf-8")  # fmt: skip
    assert _findings(project) == []


def test_a_damaged_record_is_said_and_makes_no_statement(project: Path) -> None:
    """Half of it reads as a record of less: a statement made from it would leave out the rest."""
    made = _full(project)
    before = ai_use_told.fingerprint(_loaded(project))
    whole = made.read_bytes()
    made.write_bytes(whole[: whole.index(b"purpose: editing")])
    loaded = _loaded(project)
    assert (RECORD_DAMAGED, FAIL) in _findings(project)
    made_of_it = statement.ai_use_statement(loaded)
    assert made.name in made_of_it.why and "declare ai-use" in made_of_it.why
    said = ai_use_told.told(loaded)
    assert [(one["record"], one["later"]) for one in said["damaged"]] == [
        (f"{FOLDER}/{made.name}", False)]  # fmt: skip
    assert said["statement"]["text"] is None
    assert validate(said, "ai-use", project).ok
    assert ai_use_told.fingerprint(loaded) != before
    assert any(made.name in line and "cut short" in line for line in describe(loaded))
    # What it still says is held to all the same.
    assert [work.model for work in model_work(loaded)] == ["claude-opus-5-6"]


def test_an_unreadable_record_is_never_no_use(project: Path) -> None:
    _full(project).write_bytes(b"\xff\xfe\x00")
    loaded = _loaded(project)
    assert _findings(project) == [(RECORD_DAMAGED, FAIL)]
    assert statement.ai_use_statement(loaded).why
    assert "No record shows a model's work." not in describe(loaded)
