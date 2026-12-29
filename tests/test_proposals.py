"""The changes the app's assistant proposes, from the model's asking to the file and its record
(`serve/proposals.py`). A stand-in for the model gives the tool what a test says."""

from __future__ import annotations

import shutil
import threading
from pathlib import Path

import pytest

pytest.importorskip("pygls")

from held_json import validator  # noqa: E402
from test_changes import MAIN, RISK, TEXT, written  # noqa: E402
from test_proposed import OTHERS  # noqa: E402

from manuscript_guard import ai_use_record, guard_rules, hold  # noqa: E402
from manuscript_guard.contracts._schema import read_structured  # noqa: E402
from manuscript_guard.serve import changes, jobs, proposals, texts  # noqa: E402
from manuscript_guard.serve.changes import DRAFTING, EDITING, NotMade  # noqa: E402
from manuscript_guard.serve.proposals import NOT_TAKEN, PROPOSE_EDIT, Proposals  # noqa: E402
from manuscript_guard.text_files import TextFiles, TextNotWrittenError  # noqa: E402

LINE = "The interval was wide."
BETTER = "This interval was quite wide."
#: A computer's lock takes a moment on a runner that is busy.
SOON = 60


@pytest.fixture(autouse=True)
def _its_own_locks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(hold.FOLDER, str(tmp_path / "holds"))


@pytest.fixture
def paper(tmp_path: Path) -> Path:
    return written(tmp_path / "paper")


@pytest.fixture
def record(paper: Path) -> Path:
    return ai_use_record.begin(paper, provider="anthropic", model="claude-opus-5-6")


def asks(passage: str = LINE, words: str = BETTER, **more: str) -> dict[str, str]:
    """What the model gives the tool."""
    return {"file": MAIN, "passage": passage, "words": words, "why": "It reads better.",
            "purpose": EDITING, **more}  # fmt: skip


def proposed(held: Proposals, paper: Path, record: Path, **given: str) -> proposals.Proposal:
    return held.propose(paper, asks(**given), record=record, answered="claude-opus-5-6-20261101")


def on_disk(paper: Path) -> str:
    return (paper / MAIN).read_text(encoding="utf-8")


def digest(paper: Path) -> str:
    return texts.read(texts.Asked(paper, MAIN))["digest"]


def accept(held: Proposals, paper: Path, one: proposals.Proposal, words: str | None = None,
           text: str = TEXT) -> dict:  # fmt: skip
    return held.accept(one.id, text=text, digest=digest(paper), words=words)


def changes_of(record: Path) -> list[dict]:
    return read_structured(record)["changes"]


def files(root: Path) -> dict[str, bytes]:
    return {one.relative_to(root).as_posix(): one.read_bytes()
            for one in root.rglob("*") if one.is_file()}  # fmt: skip


# ------------------------------------------------------------------------- proposing one


def test_a_change_proposed_is_in_no_file_and_is_shown_whole(paper: Path, record: Path) -> None:
    before, held = files(paper), Proposals()
    one = proposed(held, paper, record)
    assert files(paper) == before
    shown = one.as_data()
    validator("assistant-proposal").validate(shown)
    assert (shown["file"], shown["section"], shown["purpose"]) == (MAIN, "Results", EDITING)
    assert (shown["passage"], shown["words"]) == (LINE, BETTER)
    assert shown["digest"] == digest(paper)
    assert "".join(part["now"] for part in shown["parts"]) == BETTER
    assert shown["report"]["ok"] and shown["why"] == "It reads better."


def test_what_the_person_is_warned_of_is_with_the_change(paper: Path, record: Path) -> None:
    one = proposed(Proposals(), paper, record, words="The drug causes harm.",
                   passage="Reports of harm are associated with the drug.")  # fmt: skip
    assert [found["severity"] for found in one.as_data()["report"]["findings"]] == ["warn"]
    assert "claims more" in proposals.told_to_the_model(one)


def test_the_model_is_told_that_its_change_is_in_no_file(paper: Path, record: Path) -> None:
    said = proposals.told_to_the_model(proposed(Proposals(), paper, record))
    assert "in no file" in said and str(paper) not in said


def test_nothing_the_assistant_may_ask_for_accepts(paper: Path, record: Path) -> None:
    """It has one tool here, which proposes: accepting is a request of the window."""
    assert PROPOSE_EDIT.name == "propose_edit" and "accept" not in PROPOSE_EDIT.schema["properties"]
    held = Proposals()
    for more in ({"accept": "true"}, {"taken": "as proposed"}):
        with pytest.raises(NotMade) as no:
            held.propose(paper, {**asks(), **more}, record=record, answered=None)
        assert no.value.code == changes.MALFORMED
    assert on_disk(paper) == TEXT and changes_of(record) == []


@pytest.mark.parametrize("given", [
    {}, {"file": MAIN}, {**asks(), "words": None}, {**asks(), "passage": [LINE]},
    {**asks(), "purpose": "figures"}, {**asks(), "why": "x" * 5_000},
])  # fmt: skip
def test_what_is_no_proposal_is_refused(paper: Path, record: Path, given: dict) -> None:
    with pytest.raises(NotMade) as no:
        Proposals().propose(paper, given, record=record, answered=None)
    assert no.value.code == changes.MALFORMED and "purpose" in str(no.value)


def test_no_file_but_the_text_can_be_changed_by_a_proposal(paper: Path, record: Path) -> None:
    """Each file the guard names, a table the analysis wrote, and one of each kind that is on no
    list. The same change to the text is proposed."""
    line = "Another line, and not the same as any.\n"
    for name, text in OTHERS.items():
        (paper / name).parent.mkdir(parents=True, exist_ok=True)
        (paper / name).write_text(text + line, encoding="utf-8", newline="\n")
    (paper / "manuscript" / "table.md").write_text(line, encoding="utf-8")
    (paper / "analysis" / "table.py").write_text(
        'Path("manuscript/table.md").write_text(table)\n', encoding="utf-8")  # fmt: skip
    (paper / MAIN).write_text(TEXT + "\n" + line, encoding="utf-8", newline="\n")
    before, held = files(paper), Proposals()
    for name in (*OTHERS, "paper.yaml", "manuscript/table.md", "results/risk.json",
                 record.relative_to(paper).as_posix(), str(paper / MAIN)):  # fmt: skip
        with pytest.raises(NotMade) as no:
            proposed(held, paper, record, file=name, passage=line, words="Mine.\n")
        assert no.value.code == changes.NO_PLACE, name
        assert str(paper.parent) not in str(no.value).replace(name, "")
    assert files(paper) == before and not held.held
    assert proposed(held, paper, record, passage=line, words="Mine.\n").words == "Mine.\n"


def test_where_the_guard_fails_the_answer_is_no(
    paper: Path, record: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    held = Proposals()
    one = proposed(held, paper, record)

    def broken(*_given: object) -> None:
        raise RuntimeError("a fault of the guard's own")

    monkeypatch.setattr(guard_rules, "_refusal", broken)
    with pytest.raises(NotMade):
        proposed(held, paper, record)
    with pytest.raises(jobs.Refused):
        accept(held, paper, one)
    assert on_disk(paper) == TEXT and changes_of(record) == []


# -------------------------------------------------------------------------- accepting one


def test_a_change_accepted_is_in_the_text_and_in_the_record(paper: Path, record: Path) -> None:
    held = Proposals()
    one = proposed(held, paper, record)
    done = accept(held, paper, one)
    now = TEXT.replace(LINE, BETTER)
    assert on_disk(paper) == now
    assert done == {"file": MAIN, "digest": digest(paper), "text": now, "taken": "as proposed"}
    [row] = changes_of(record)
    assert {name: row[name] for name in row if name not in ("id", "accepted_on")} == {
        "answered": "claude-opus-5-6-20261101", "purpose": EDITING, "file": MAIN,
        "section": "Results", "proposed": BETTER, "taken": "as proposed"}  # fmt: skip


def test_a_change_is_taken_once(paper: Path, record: Path) -> None:
    held = Proposals()
    one = proposed(held, paper, record)
    accept(held, paper, one)
    for again in (lambda: accept(held, paper, one, text=on_disk(paper)),
                  lambda: held.refuse(one.id)):  # fmt: skip
        with pytest.raises(jobs.Refused) as no:
            again()
        assert no.value.code == NOT_TAKEN and no.value.data["why"] == proposals.GONE
    assert len(changes_of(record)) == 1 and read_structured(record)["refused"] == 0


@pytest.mark.parametrize(("words", "how"), [
    ("The interval was a wide one.", "changed"),
    ("This interval was wide.", "in part"),
])  # fmt: skip
def test_a_change_taken_otherwise_says_so_and_keeps_what_was_proposed(
    paper: Path, record: Path, words: str, how: str
) -> None:
    held = Proposals()
    done = accept(held, paper, proposed(held, paper, record), words)
    assert done["taken"] == how and on_disk(paper) == TEXT.replace(LINE, words)
    [row] = changes_of(record)
    assert (row["taken"], row["proposed"]) == (how, BETTER)
    assert words not in record.read_text(encoding="utf-8"), "the person's words are in the paper"


def test_a_part_is_checked_as_it_will_be(paper: Path, record: Path) -> None:
    """The whole moves a number, and a part of it takes it away and puts it nowhere."""
    held = Proposals()
    now = "In {{results.n}} reports the risk was {{results.risk}} [@lee2019]."
    one = proposed(held, paper, record, passage=RISK, words=now)
    part = "".join(each.was if "results.n}}" in each.now else each.now
                   for each in changes.parts(RISK, now))  # fmt: skip
    assert changes.taken(RISK, now, part) == "in part"
    before = files(paper)
    with pytest.raises(jobs.Refused) as no:
        accept(held, paper, one, part)
    assert no.value.code == NOT_TAKEN and no.value.data["why"] == changes.FACTS
    assert no.value.data["report"]["findings"], "the page shows which"
    assert files(paper) == before
    assert accept(held, paper, one)["taken"] == "as proposed"


def test_what_the_person_typed_meanwhile_is_saved_with_it(paper: Path, record: Path) -> None:
    held = Proposals()
    one = proposed(held, paper, record)
    typed = TEXT.replace("more than chance", "more than chance would give")
    done = accept(held, paper, one, text=typed)
    assert on_disk(paper) == typed.replace(LINE, BETTER) == done["text"]


def test_a_passage_the_person_wrote_again_meanwhile_is_not_written_over(
    paper: Path, record: Path
) -> None:
    held = Proposals()
    one = proposed(held, paper, record)
    for typed in (TEXT.replace(LINE, "It was wide."), TEXT + LINE):
        with pytest.raises(jobs.Refused) as no:
            accept(held, paper, one, text=typed)
        assert no.value.data["why"] == changes.NOT_ONCE
    assert on_disk(paper) == TEXT and changes_of(record) == []


def test_a_file_that_changed_outside_is_not_written_over(
    paper: Path, record: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nor is anything recorded and taken back: an engine killed in between would leave a mark that
    fits no file."""
    held = Proposals()
    monkeypatch.setattr(ai_use_record, "accepted", killed)
    one, was = proposed(held, paper, record), digest(paper)
    (paper / MAIN).write_text(TEXT + "Ada's.\n", encoding="utf-8", newline="\n")
    with pytest.raises(jobs.Refused) as no:
        held.accept(one.id, text=TEXT, digest=was, words=None)
    assert no.value.code == texts.CHANGED
    assert on_disk(paper) == TEXT + "Ada's.\n" and changes_of(record) == []


def test_the_endings_and_the_mark_of_the_file_stay(paper: Path, record: Path) -> None:
    (paper / MAIN).write_bytes(b"\xef\xbb\xbf" + TEXT.replace("\n", "\r\n").encode())
    held = Proposals()
    accept(held, paper, proposed(held, paper, record))
    now = TEXT.replace(LINE, BETTER).replace("\n", "\r\n").encode()
    assert (paper / MAIN).read_bytes() == b"\xef\xbb\xbf" + now


def test_lines_that_a_model_ends_otherwise_are_the_file_s(paper: Path, record: Path) -> None:
    held = Proposals()
    one = proposed(held, paper, record, passage=f"## Results\r\n\r\n{RISK} {LINE}",
                   words=f"## Results\r\n\r\n{RISK}\r{BETTER}")  # fmt: skip
    assert "\r" not in one.passage + one.words
    assert accept(held, paper, one, one.words.replace("\n", "\r\n"))["taken"] == "as proposed"
    assert on_disk(paper) == TEXT.replace(f"{RISK} {LINE}", f"{RISK}\n{BETTER}")
    assert b"\r" not in (paper / MAIN).read_bytes()


def test_a_change_refused_is_counted_and_its_words_are_nowhere(paper: Path, record: Path) -> None:
    held = Proposals()
    held.refuse(proposed(held, paper, record).id)
    assert not held.held and on_disk(paper) == TEXT
    assert read_structured(record)["refused"] == 1
    assert BETTER not in record.read_text(encoding="utf-8")


def test_a_conversation_that_ends_takes_its_proposals_with_it(paper: Path, record: Path) -> None:
    held = Proposals()
    another = ai_use_record.begin(paper, provider="ollama", model="llama")
    one, two = proposed(held, paper, record), proposed(held, paper, another)
    held.forget(record)
    assert set(held.held) == {two.id} and one.id != two.id
    assert read_structured(record)["refused"] == 0, "nobody refused it"


# ----------------------------------------------------------------- the record, then the text


def test_the_record_is_written_before_the_text_and_marked_until_after(
    paper: Path, record: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    held, seen = Proposals(), []
    one, before = proposed(held, paper, record), digest(paper)
    write = TextFiles.write

    def looks(self: TextFiles, new: dict) -> None:
        [row] = changes_of(record)
        seen.append((on_disk(paper), row["unfinished"]))
        write(self, new)

    monkeypatch.setattr(TextFiles, "write", looks)
    accept(held, paper, one)
    [(text, mark)] = seen
    assert text == TEXT
    assert mark == {"before": before, "after": digest(paper), "computer": hold.computer(),
                    "passage": LINE, "words": BETTER}  # fmt: skip
    assert "unfinished" not in changes_of(record)[0]


def test_a_text_that_cannot_be_written_leaves_no_record_of_it(
    paper: Path, record: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def locked(*_given: object) -> None:
        raise TextNotWrittenError("another program holds it")

    held = Proposals()
    one = proposed(held, paper, record)
    with monkeypatch.context() as patched:
        patched.setattr(TextFiles, "write", locked)
        with pytest.raises(jobs.Refused) as no:
            accept(held, paper, one)
    assert no.value.code == texts.NOT_SAVED
    assert on_disk(paper) == TEXT and changes_of(record) == []
    assert accept(held, paper, one)["taken"] == "as proposed", "it is still there to be taken"


def test_a_text_that_was_written_after_all_keeps_its_record(
    paper: Path, record: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A disk on a network that writes, and answers that it could not."""
    write = TextFiles.write

    def writes_and_fails(self: TextFiles, new: dict) -> None:
        write(self, new)
        raise TextNotWrittenError("the network was lost")

    held = Proposals()
    one = proposed(held, paper, record)
    with monkeypatch.context() as patched:
        patched.setattr(TextFiles, "write", writes_and_fails)
        with pytest.raises(jobs.Refused):
            accept(held, paper, one)
    assert on_disk(paper) == TEXT.replace(LINE, BETTER)
    assert Proposals().unfinished(paper)["settled"] == 1
    assert [row["proposed"] for row in changes_of(record)] == [BETTER]


def test_a_change_that_cannot_be_recorded_is_not_made(paper: Path, record: Path) -> None:
    held = Proposals()
    one = proposed(held, paper, record)
    record.write_text(record.read_text(encoding="utf-8").replace("refused: 0", "refused: 7"),
                      encoding="utf-8")  # fmt: skip
    for does in (lambda: accept(held, paper, one), lambda: held.refuse(one.id)):
        with pytest.raises(jobs.Refused) as no:
            does()
        assert no.value.code == texts.NOT_SAVED and record.name in no.value.message
    assert on_disk(paper) == TEXT and set(held.held) == {one.id}


class Killed(BaseException):
    """The engine ends here, whatever it was doing."""


def killed(*_given: object, **_more: object) -> None:
    raise Killed


def stopped(paper: Path, record: Path, monkeypatch: pytest.MonkeyPatch, where: object,
            name: str, words: str | None = None) -> None:  # fmt: skip
    """A change accepted by an engine that is killed as it calls `name`."""
    held = Proposals()
    one = proposed(held, paper, record)
    with monkeypatch.context() as patched:
        patched.setattr(where, name, killed)
        with pytest.raises(Killed):
            accept(held, paper, one, words)


def test_killed_before_the_text_was_written_the_change_is_offered_again(
    paper: Path, record: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mine = "The interval was a wide one."
    stopped(paper, record, monkeypatch, TextFiles, "write", mine)
    assert on_disk(paper) == TEXT and "unfinished" in changes_of(record)[0]
    held = Proposals()
    found = held.unfinished(paper)
    validator("assistant-unfinished").validate(found)
    [offered] = found["offered"]
    assert (found["settled"], found["asks"], found["unread"]) == (0, [], [])
    assert (offered["file"], offered["passage"], offered["words"]) == (MAIN, LINE, mine)
    assert offered["section"] == "Results" and offered["why"] is None
    assert changes_of(record) == [], "it was not made, so it is on no record"
    done = held.accept(offered["proposal"], text=TEXT, digest=digest(paper), words=None)
    assert on_disk(paper) == TEXT.replace(LINE, mine) and done["taken"] == "changed"
    [row] = changes_of(record)
    assert (row["proposed"], row["answered"]) == (BETTER, "claude-opus-5-6-20261101")


def test_killed_after_the_text_was_written_the_mark_goes(
    paper: Path, record: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stopped(paper, record, monkeypatch, ai_use_record, "finished")
    assert on_disk(paper) == TEXT.replace(LINE, BETTER)
    assert "unfinished" in changes_of(record)[0]
    found = Proposals().unfinished(paper)
    assert found == {"settled": 1, "offered": [], "asks": [], "unread": []}
    [row] = changes_of(record)
    assert "unfinished" not in row and row["proposed"] == BETTER
    assert Proposals().unfinished(paper)["settled"] == 0


@pytest.mark.parametrize("is_in", [True, False])
def test_a_text_that_is_neither_is_for_the_person_to_say(
    paper: Path, record: Path, monkeypatch: pytest.MonkeyPatch, is_in: bool
) -> None:
    stopped(paper, record, monkeypatch, ai_use_record, "finished")
    (paper / MAIN).write_text(on_disk(paper) + "Ada's.\n", encoding="utf-8", newline="\n")
    held = Proposals()
    found = held.unfinished(paper)
    [asked] = found["asks"]
    assert (found["settled"], found["offered"]) == (0, [])
    assert (asked["file"], asked["passage"], asked["words"]) == (MAIN, LINE, BETTER)
    assert "unfinished" in changes_of(record)[0], "until they have"
    held.settle(paper, asked["change"], is_in=is_in)
    assert [one["proposed"] for one in changes_of(record)] == ([BETTER] if is_in else [])
    assert held.unfinished(paper)["asks"] == []
    for change in (asked["change"], "no/such", "../x/1", ""):
        with pytest.raises(jobs.Refused) as no:
            held.settle(paper, change, is_in=is_in)
        assert no.value.data["why"] == proposals.GONE
    assert "Ada's." in on_disk(paper)


def test_a_file_that_is_gone_is_asked_of_and_one_that_is_held_waits(
    paper: Path, record: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stopped(paper, record, monkeypatch, ai_use_record, "finished")

    def held_by_another(path: Path) -> bytes:
        raise PermissionError(13, "Permission denied", str(path))

    with monkeypatch.context() as patched:
        patched.setattr(texts, "held_bytes", held_by_another)
        assert Proposals().unfinished(paper) == {
            "settled": 0, "offered": [], "asks": [], "unread": [MAIN]}  # fmt: skip
    (paper / MAIN).unlink()
    assert len(Proposals().unfinished(paper)["asks"]) == 1
    assert "unfinished" in changes_of(record)[0]


def test_a_mark_of_another_computer_is_left_to_it(
    paper: Path, record: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A synced folder brings the record before the text."""
    stopped(paper, record, monkeypatch, TextFiles, "write")
    monkeypatch.setenv(hold.FOLDER, str(tmp_path / "of another computer"))
    before = files(paper)
    assert Proposals().unfinished(paper) == {
        "settled": 0, "offered": [], "asks": [], "unread": []}  # fmt: skip
    assert files(paper) == before


@pytest.mark.parametrize("damage", [
    lambda held: held[:-40], lambda held: held.replace(b"refused: 0", b"refused: 7"),
])  # fmt: skip
def test_a_record_that_cannot_be_gone_by_is_left_as_it_is(
    paper: Path, record: Path, monkeypatch: pytest.MonkeyPatch, damage
) -> None:
    stopped(paper, record, monkeypatch, TextFiles, "write")
    was = damage(record.read_bytes())
    record.write_bytes(was)
    assert Proposals().unfinished(paper) == {
        "settled": 0, "offered": [], "asks": [], "unread": []}  # fmt: skip
    assert record.read_bytes() == was


def test_a_mark_that_names_a_file_outside_the_paper_is_not_looked_at(
    paper: Path, record: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No record of this engine's does. Somebody who shares the folder could write one."""
    stopped(paper, record, monkeypatch, ai_use_record, "finished")
    outside = paper.parent / "other.md"
    shutil.copy(paper / MAIN, outside)
    held = read_structured(record)
    held["changes"][0]["file"] = "../other.md"
    ai_use_record._put(record, held)
    found = Proposals().unfinished(paper)
    assert found["settled"] == 0 and [one["file"] for one in found["asks"]] == ["../other.md"]


# ------------------------------------------------------------------------- two at once


def test_two_windows_that_take_one_change_take_it_once(paper: Path, record: Path) -> None:
    held, ended = Proposals(), []
    one, was = proposed(held, paper, record), digest(paper)
    together = threading.Barrier(2)

    def takes() -> None:
        together.wait(SOON)
        try:
            ended.append(held.accept(one.id, text=TEXT, digest=was, words=None)["taken"])
        except jobs.Refused as no:
            ended.append(no.data["why"])

    threads = [threading.Thread(target=takes) for _ in range(2)]
    for each in threads:
        each.start()
    for each in threads:
        each.join(SOON)
    assert sorted(ended) == ["as proposed", proposals.GONE]
    assert len(changes_of(record)) == 1


def test_a_project_opened_while_a_change_is_written_waits_for_it(
    paper: Path, record: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The mark is there and the text is not yet. Taken for a change nobody finished, it would be
    taken off the record, and the text written all the same."""
    held = Proposals()
    one = proposed(held, paper, record)
    writing, go = threading.Event(), threading.Event()
    write = TextFiles.write

    def slow(self: TextFiles, new: dict) -> None:
        writing.set()
        assert go.wait(SOON)
        write(self, new)

    monkeypatch.setattr(TextFiles, "write", slow)
    found: list[dict] = []
    first = threading.Thread(target=accept, args=(held, paper, one))
    second = threading.Thread(target=lambda: found.append(Proposals().unfinished(paper)))
    first.start()
    try:
        assert writing.wait(SOON)
        second.start()
        second.join(0.5)
        assert second.is_alive(), "it waits"
    finally:
        go.set()
    first.join(SOON)
    second.join(SOON)
    assert found == [{"settled": 0, "offered": [], "asks": [], "unread": []}]
    assert on_disk(paper) == TEXT.replace(LINE, BETTER) and len(changes_of(record)) == 1


def test_a_paper_moved_meanwhile_takes_no_change(paper: Path, record: Path) -> None:
    held = Proposals()
    one = proposed(held, paper, record)
    shutil.move(paper, paper.with_name("moved"))
    with pytest.raises((jobs.Refused, jobs.JsonRpcException)):
        held.accept(one.id, text=TEXT, digest="0" * 64, words=None)
    assert not paper.exists(), "and none is made"


def test_the_person_says_what_it_was_for(paper: Path, record: Path) -> None:
    """What the model says is its word. The change is held to what the person says."""
    held = Proposals()
    new = proposed(held, paper, record, purpose=DRAFTING,
                   words=LINE + " Its lower bound was {{results.low}}.")  # fmt: skip
    with pytest.raises(jobs.Refused) as no:
        held.accept(new.id, text=TEXT, digest=digest(paper), purpose=EDITING)
    assert no.value.data["why"] == changes.FACTS and changes_of(record) == []
    other = proposed(held, paper, record, purpose=DRAFTING)
    held.accept(other.id, text=TEXT, digest=digest(paper), purpose=EDITING)
    assert changes_of(record)[0]["purpose"] == EDITING


def test_a_drafted_sentence_is_recorded_as_drafting(paper: Path, record: Path) -> None:
    held = Proposals()
    one = proposed(held, paper, record, words=LINE + " Its lower bound was {{results.low}}.",
                   purpose=DRAFTING)  # fmt: skip
    accept(held, paper, one)
    assert changes_of(record)[0]["purpose"] == DRAFTING
