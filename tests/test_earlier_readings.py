"""A figure read a second time: the new reading is the one `check` goes by, and the first is kept.

Two commands file one, `review --finished` whole and `review --record-figure` as a form, and both
put the reading that is there aside the same way (`earlier_readings`): not a byte of it changes,
the author's reply to it goes with it, and where anything stands in the way nothing is filed.
"""

from __future__ import annotations

import os
import stat
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml
from test_figures_told import MAIN, REVIEW, drawn_again, edited, only, told
from test_finished_figure import BY, SVG, asked, filed, record, seen, under
from test_review_quotes import loaded

from manuscript_guard import assurance, earlier_readings
from manuscript_guard.cli import main
from manuscript_guard.finished_reading import NotFiledError
from manuscript_guard.gates.figure_review import check_figure_reviews
from manuscript_guard.gates.figures import content_digest
from manuscript_guard.text_files import TextFiles, TextNotWrittenError

FIRST, SECOND = (REVIEW.with_name(f"forest.earlier-{n}.review.yaml") for n in (1, 2))
REPLY = REVIEW.with_name("forest.reply.yaml")
FIRST_REPLY = REVIEW.with_name("forest.earlier-1.reply.yaml")
#: Who read the example's figure.
MODEL = "claude-opus-5"


def answered(root: Path) -> bytes:
    """The author's reply to the first finding of the example's reading, beside it."""
    (root / REPLY).write_text(yaml.safe_dump({
        "schema": "manuscript-guard/figure-review-reply/1", "figure": "forest.svg",
        "answers": [{"finding": record(root)["findings"][0]["message"],
                     "quote": "The estimate is shown in Figure 1"}],
    }), "utf-8")  # fmt: skip
    return (root / REPLY).read_bytes()


def codes(root: Path) -> set[str]:
    return {one.code for one in check_figure_reviews(loaded(root), content_digest).findings}


def by_hand(root: Path, by: str = BY) -> int:
    return main(["review", str(root), "--record-figure", "forest", "--by", by, "--verdict", "pass"])


FILES: dict[str, Callable[[Path], int]] = {
    "whole": lambda root: filed(root, asked(root)), "a form": by_hand}  # fmt: skip


@pytest.mark.parametrize("way", FILES)
def test_the_reading_it_had_is_kept_with_the_reply_to_it(project: Path, capsys, way: str) -> None:
    was, reply, before = (project / REVIEW).read_bytes(), answered(project), under(project)
    assert FILES[way](project) == 0
    assert (f"the reading it had, by {MODEL} on 2026-08-03, is kept as "
            in (said := capsys.readouterr().out)) and FIRST.name in said  # fmt: skip
    after = under(project)
    assert (after[FIRST.as_posix()], after[FIRST_REPLY.as_posix()]) == (was, reply)
    assert record(project)["reviewed_by"] == BY
    assert set(after) - set(before) == {FIRST.as_posix(), FIRST_REPLY.as_posix()}
    assert set(before) - set(after) == {REPLY.as_posix()}


def test_check_goes_by_the_newest(project: Path, capsys) -> None:
    answered(project)
    assert filed(project, asked(project, verdict="concerns", findings=[])) == 0
    assert codes(project) == {"figure-review-concerns"}
    one = only(told(capsys, project))
    assert (one["state"], one["reading"]["by"], one["review_file"]) == (
        "concerns", BY, REVIEW.as_posix())  # fmt: skip
    (kept,) = one["earlier"]
    assert (kept["file"], kept["reading"]["by"]) == (FIRST.as_posix(), MODEL)
    assert [raised["answer"] for raised in kept["reading"]["raised"]] == [
        "The estimate is shown in Figure 1", None]  # fmt: skip
    assert main(["review", str(project), "--figures"]) == 0
    assert capsys.readouterr().out.endswith(
        f"who has concerns; before that, {MODEL} passed it\n")  # fmt: skip


def test_each_reading_has_its_number_and_the_newest_is_told_first(project: Path, capsys) -> None:
    for by in ("Ada", "Ben"):
        assert filed(project, asked(project, reader=by)) == 0
        drawn_again(project) if by == "Ada" else None
    one = only(told(capsys, project))
    assert [(kept["file"], kept["reading"]["by"]) for kept in one["earlier"]] == [
        (SECOND.as_posix(), "Ada"), (FIRST.as_posix(), MODEL)]  # fmt: skip
    assert one["reading"]["by"] == "Ben"
    # A number is not used again, whatever became of those before it.
    (project / FIRST).unlink()
    assert filed(project, asked(project, reader="Cléo")) == 0
    assert (project / SECOND.with_name("forest.earlier-3.review.yaml")).is_file()
    assert not (project / FIRST).exists()


def test_a_figure_drawn_again_is_read_again(project: Path, capsys) -> None:
    drawn_again(project)
    assert codes(project) == {"figure-review-stale"}
    assert filed(project, asked(project, findings=[])) == 0
    one = only(told(capsys, project))
    assert (one["state"], one["findings"]) == ("passed", [])
    assert one["earlier"][0]["reading"]["content_sha256"] != one["content_sha256"]


def test_the_same_reading_sent_twice_is_filed_once(project: Path, capsys) -> None:
    given = asked(project)
    assert filed(project, given) == 0
    edited(project / REVIEW, lambda kept: kept.update(reviewed_on="2026-01-01"))
    before = under(project)
    assert filed(project, given) == 2
    assert "holds this reading already" in capsys.readouterr().err
    assert under(project) == before


def _begun(root: Path) -> None:
    (root / REVIEW).unlink()
    assert by_hand(root, "Ben Example") == 0


def _half_done(root: Path) -> None:
    _begun(root)
    edited(root / REVIEW, lambda kept: kept["checks"][0].update(ok=True, note="3.84 is there."))


def _wrapped(root: Path) -> None:
    """The question over two lines, as an editor may leave it, is still the question."""
    _half_done(root)
    edited(root / REVIEW, lambda kept: [
        one.update(note=one["note"].replace(" ", "\n  ", 1)) for one in kept["checks"][1:]])


@pytest.mark.parametrize(("change", "says"), [
    (_begun, "was begun and is not finished: values-match-results, axes-labelled-and-scaled"),
    (_half_done, "was begun and is not finished: axes-labelled-and-scaled"),
    (_wrapped, "was begun and is not finished: axes-labelled-and-scaled"),
    (lambda root: edited(root / REVIEW, lambda kept: kept.pop("verdict")), "cannot be read as"),
    (lambda root: (root / REVIEW).write_text("verdict: [\n", "utf-8"), "cannot be read as"),
    (lambda root: (root / REVIEW).write_bytes(b"\xff\xfe\x00"), "cannot be read as"),
])  # fmt: skip
@pytest.mark.parametrize("way", FILES)
def test_what_is_no_reading_is_not_put_aside(
    project: Path, capsys, way: str, change: Callable[[Path], None], says: str
) -> None:
    change(project)
    before = under(project)
    capsys.readouterr()
    assert FILES[way](project) == 2
    said = " ".join(capsys.readouterr().err.split())
    assert says in said and "forest.review.yaml" in said
    assert under(project) == before


def test_a_question_answered_no_is_a_reading(project: Path) -> None:
    checks = seen(caption_agrees="One series is drawn, and the caption names two.")
    checks[2]["ok"] = False
    assert filed(project, asked(project, checks=checks)) == 0
    assert filed(project, asked(project, reader="Ben Example")) == 0
    assert (project / SECOND).is_file()


@pytest.mark.parametrize("named", [REVIEW, REPLY, FIRST])
def test_what_somebody_else_writes_meanwhile_is_kept(
    project: Path, monkeypatch, capsys, named: Path
) -> None:
    answered(project)
    given, asks = asked(project), earlier_readings.Before.give_way
    then: dict[str, bytes] = {}

    def slow(self: earlier_readings.Before, text: str) -> None:
        (project / named).write_text("theirs", "utf-8")
        then.update(under(project))
        asks(self, text)

    monkeypatch.setattr(earlier_readings.Before, "give_way", slow)
    assert filed(project, given) == 2
    assert "somebody filed or changed" in capsys.readouterr().err
    monkeypatch.undo()
    assert under(project) == then


def test_a_record_that_cannot_be_written_over_leaves_all_as_it_was(
    project: Path, capsys
) -> None:
    answered(project)
    review = project / REVIEW
    os.chmod(review, stat.S_IREAD)
    if os.access(review, os.W_OK):
        pytest.skip("this account writes to a read-only file")
    before = under(project)
    try:
        assert filed(project, asked(project)) == 2
        assert "is read-only" in capsys.readouterr().err
        assert under(project) == before
    finally:
        os.chmod(review, stat.S_IREAD | stat.S_IWRITE)


def test_a_copy_that_another_filing_goes_by_is_never_taken_away(
    project: Path, monkeypatch
) -> None:
    """Two programs file over one reading. The second finds the first's copy, writes none, and is
    done; the first then fails, and its copy is the only place where the reading is."""
    was, reply = (project / REVIEW).read_bytes(), answered(project)
    first, second = (earlier_readings.before(project / SVG) for _ in range(2))
    write, waiting = TextFiles.write, [second]

    def late(self: TextFiles, texts: Any) -> None:
        if waiting:
            waiting.pop().give_way("the second")
        write(self, texts)

    monkeypatch.setattr(TextFiles, "write", late)
    with pytest.raises(NotFiledError, match="somebody filed or changed"):
        first.give_way("the first")
    assert (project / REVIEW).read_text("utf-8") == "the second"
    assert (project / FIRST).read_bytes() == was
    assert (project / FIRST_REPLY).read_bytes() == reply


def test_a_record_held_open_leaves_a_copy_that_is_told_as_no_earlier_reading(
    project: Path, monkeypatch, capsys
) -> None:
    """Another filing may have found the copy by then, so it stays, and the next one goes on from
    it. Until then the reading is the one the figure has, and it had none before."""
    was = (project / REVIEW).read_bytes()

    def held(self: TextFiles, texts: Any) -> None:
        raise TextNotWrittenError("it is open in another program")

    with monkeypatch.context() as patch:
        patch.setattr(TextFiles, "write", held)
        assert filed(project, asked(project)) == 2
    assert (project / REVIEW).read_bytes() == (project / FIRST).read_bytes() == was
    assert only(told(capsys, project))["earlier"] == []
    assert filed(project, asked(project)) == 0
    assert [kept["file"] for kept in only(told(capsys, project))["earlier"]] == [FIRST.as_posix()]


def test_a_command_stopped_half_way_leaves_one_copy_and_not_two(
    project: Path, monkeypatch
) -> None:
    was, reply = (project / REVIEW).read_bytes(), answered(project)

    def stopped(self: TextFiles, texts: Any) -> None:
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(TextFiles, "write", stopped)
        with pytest.raises(KeyboardInterrupt):
            earlier_readings.before(project / SVG).give_way("new")
    assert (project / REVIEW).read_bytes() == (project / FIRST).read_bytes() == was
    assert filed(project, asked(project)) == 0
    assert (project / FIRST).read_bytes() == was and not (project / SECOND).exists()
    assert (project / FIRST_REPLY).read_bytes() == reply and not (project / REPLY).exists()


def test_a_folder_that_takes_no_file_is_said(project: Path, monkeypatch, capsys) -> None:
    from manuscript_guard.panel import run

    def full(path: Path, text: str | bytes) -> None:
        raise OSError(28, "No space left on device")

    before = under(project)
    monkeypatch.setattr(run, "_write_new", full)
    assert filed(project, asked(project)) == 2
    said = capsys.readouterr().err
    assert "No space left on device" in said and "nothing was filed" in said
    assert under(project) == before
    with pytest.raises(TextNotWrittenError):
        earlier_readings.file_over(project / SVG, "new", None)


def test_a_figure_of_that_name_keeps_its_own_review(project: Path, capsys) -> None:
    """`forest.earlier-1.svg` is somebody's figure: its review is no earlier one of `forest`."""
    other = project / SVG.with_name("forest.earlier-1.svg")
    other.write_bytes((project / SVG).read_bytes())
    (project / FIRST).write_bytes((project / REVIEW).read_bytes())
    edited(project / FIRST, lambda kept: kept.update(content_sha256=content_digest(other)))
    was = (project / FIRST).read_bytes()
    said = {one["name"]: one for one in told(capsys, project)["figures"]}
    assert said["forest.svg"]["earlier"] == [] and said[other.name]["state"] == "passed"
    assert filed(project, asked(project)) == 0
    assert (project / FIRST).read_bytes() == was and (project / SECOND).is_file()
    said = {one["name"]: one for one in told(capsys, project)["figures"]}
    assert [kept["file"] for kept in said["forest.svg"]["earlier"]] == [SECOND.as_posix()]
    assert said[other.name]["earlier"] == []


def test_with_dry_run_it_says_where_it_would_be_kept(project: Path, capsys) -> None:
    answered(project)
    before = under(project)
    assert filed(project, asked(project), "--dry-run") == 0
    said = capsys.readouterr().out
    assert f"would be kept as {FIRST.as_posix()}" in said and "nothing was filed" in said
    assert under(project) == before


def test_an_earlier_reading_that_was_spoiled_is_named(project: Path, capsys) -> None:
    assert filed(project, asked(project)) == 0
    (project / FIRST).write_text("verdict: [\n", "utf-8")
    one = only(told(capsys, project))
    assert one["state"] == "passed"
    assert one["earlier"] == [{"file": FIRST.as_posix(), "reading": None}]
    assert main(["review", str(project), "--figures"]) == 0
    assert f"before that, {FIRST.as_posix()}, which cannot be read" in capsys.readouterr().out


def test_an_earlier_reading_is_still_on_record_everywhere_else(project: Path) -> None:
    """The AI use counts the model that made it, the audit sheet lists it, and a deposit leaves it
    out as it leaves every review out."""
    from manuscript_guard.annotate import figure_sheet
    from manuscript_guard.contracts import load_namespace
    from manuscript_guard.deposit import plan_package
    from manuscript_guard.gates.ai_use import model_work

    edited(project / REVIEW, lambda kept: kept.update(reviewed_by="anthropic/claude-opus-5"))
    answered(project)
    assert filed(project, asked(project)) == 0
    paper = loaded(project)
    assert [(work.model, work.record) for work in model_work(paper)
            if work.did == "read a figure"] == [(MODEL, FIRST.as_posix())]  # fmt: skip
    _namespace, results, _literature, _report = load_namespace(paper)
    sheet = figure_sheet(paper, results)
    assert f"**Reviewed** by {BY} on " in sheet
    assert "Reviewed earlier by anthropic/claude-opus-5 on 2026-08-03 — verdict pass." in sheet
    withheld = {one.path for one in plan_package(paper, results).withheld}
    assert {FIRST.as_posix(), FIRST_REPLY.as_posix(), REVIEW.as_posix()} <= withheld


def test_the_audit_sheet_gives_what_a_reader_found_in_their_words(project: Path) -> None:
    """It asked each finding for a field that no review has, and printed a severity alone."""
    from manuscript_guard.annotate import figure_sheet
    from manuscript_guard.contracts import load_namespace

    paper = loaded(project)
    sheet = figure_sheet(paper, load_namespace(paper)[1])
    assert "- *warn*: The annotation reaches the right edge of the canvas." in sheet


def test_check_counts_a_figure_read_twice_as_one_review(project: Path) -> None:
    """What the run rests on is the newest reading, and nobody who read the figure before."""
    first = f"1 figure review, by {MODEL} on 2026-08-03"
    assert assurance._figures(loaded(project)) == [first]
    assert filed(project, asked(project)) == 0
    (said,) = assurance._figures(loaded(project))
    assert said.startswith(f"1 figure review, by {BY} on ")
    # A picture may have such a name itself, and its review is no earlier one.
    other = project / SVG.with_name("forest.earlier-1.svg")
    other.write_bytes((project / SVG).read_bytes())
    (said,) = assurance._figures(loaded(project))
    assert said.startswith(f"2 figure reviews, by {BY}, {MODEL}, the last on ")


# ------------------------------------------------------------- limits, written in Known gaps


def test_check_does_not_say_that_an_earlier_reader_had_concerns(project: Path, capsys) -> None:
    given = asked(project, verdict="concerns", findings=[])
    assert filed(project, given) == 0
    assert codes(project) == {"figure-review-concerns"}
    assert filed(project, asked(project, reader="Ben Example", findings=[])) == 0
    assert codes(project) == set()
    one = only(told(capsys, project))
    assert one["earlier"][0]["reading"]["verdict"] == "concerns"
    assert one["earlier"][0]["reading"]["content_sha256"] == one["content_sha256"]


def test_a_figure_drawn_back_as_it_was_is_asked_for_again(project: Path) -> None:
    drawn = (project / SVG).read_bytes()
    drawn_again(project)
    assert filed(project, asked(project, findings=[])) == 0
    assert codes(project) == set()
    (project / SVG).write_bytes(drawn)
    assert codes(project) == {"figure-review-stale"}


def test_a_placed_figure_s_earlier_reading_is_beside_it(project: Path, capsys) -> None:
    picture = project / "manuscript" / "media" / "flow.svg"
    picture.parent.mkdir()
    picture.write_bytes((project / SVG).read_bytes())
    text = (project / MAIN).read_text(encoding="utf-8")
    (project / MAIN).write_text(text + "\n![Flow](manuscript/media/flow.svg)\n", "utf-8")
    name, shown = "manuscript/media/flow.svg", content_digest(picture)
    for by in ("Ada", "Ben"):
        given = asked(project, figure=name, reader=by, content_sha256=shown)
        assert filed(project, given) == 0
    said = {one["file"]: one for one in told(capsys, project)["figures"]}
    assert [(kept["file"], kept["reading"]["by"]) for kept in said[name]["earlier"]] == [
        ("manuscript/media/flow.earlier-1.review.yaml", "Ada")]  # fmt: skip
    assert said[SVG.as_posix()]["earlier"] == []
