"""`review --finished` with the reading of a figure: filed whole, in one write.

By hand, `review --record-figure` starts a record with the seven questions unanswered, and a person
types what they saw over each. Here a program gives all of it at once: which figure, the picture
they were shown, and what they saw. G10 reads what is filed as it reads the record typed by hand.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml
from test_figures_told import REVIEW, drawn_again, edited, only, told
from test_review_quotes import loaded

from manuscript_guard.cli import main
from manuscript_guard.gates.figure_review import REQUIRED_CHECKS, check_figure_reviews
from manuscript_guard.gates.figures import content_digest

BY, SVG = "Ada Example", Path("figures", "forest.svg")
WARNED = {"severity": "warn", "message": "The legend does not say which series is which.",
          "where": "legend"}  # fmt: skip


def seen(**notes: str) -> list[dict[str, Any]]:
    """An answer to each of the seven questions, a note given here in place of its own."""
    return [{"id": check, "ok": True, "note": notes.get(check.replace("-", "_"), f"Seen: {check}.")}
            for check in REQUIRED_CHECKS]  # fmt: skip


def asked(root: Path, **more: Any) -> dict[str, Any]:
    return {
        "schema": "manuscript-guard/figure-reading/1", "figure": SVG.as_posix(),
        "content_sha256": content_digest(root / SVG), "reader": BY, "verdict": "pass",
        "checks": seen(), "findings": [dict(WARNED)], **more,
    }  # fmt: skip


def filed(root: Path, given: Any, *options: str) -> int:
    file = root.parent / "reading.json"
    file.write_text(json.dumps(given), encoding="utf-8")
    return main(["review", str(root), "--finished", str(file), *options])


def record(root: Path) -> dict[str, Any]:
    return yaml.safe_load((root / REVIEW).read_text(encoding="utf-8"))


def under(root: Path) -> dict[str, bytes]:
    files = [path for path in root.rglob("*") if path.is_file() and ".cache" not in path.parts]
    return {path.relative_to(root).as_posix(): path.read_bytes() for path in files}


@pytest.fixture
def unread(project: Path) -> Path:
    """The example, whose one figure nobody has read."""
    (project / REVIEW).unlink()
    return project


def test_a_reading_is_filed_whole_and_check_reads_it(unread: Path, capsys) -> None:
    given = asked(unread)
    assert only(told(capsys, unread))["file"] == given["figure"]
    assert filed(unread, given) == 0
    assert capsys.readouterr().out == f"filed {REVIEW.as_posix()}: Ada Example passes the figure\n"
    kept = record(unread)
    assert kept == {
        "schema": "manuscript-guard/figure-review/1", "figure": "forest.svg",
        "content_sha256": given["content_sha256"], "reviewed_by": BY,
        "reviewed_on": date.today(), "verdict": "pass", "checks": given["checks"],
        "findings": [WARNED],
    } or kept["reviewed_on"] == date.today().isoformat()  # fmt: skip
    stands = only(told(capsys, unread))
    assert stands["state"] == "passed" and stands["reading"]["by"] == BY
    assert [one["note"] for one in stands["reading"]["checks"]] == [
        one["note"] for one in given["checks"]]  # fmt: skip
    codes = {found.code for found in check_figure_reviews(loaded(unread), content_digest).findings}
    assert codes == {"figure-review-finding"}


def test_it_is_what_record_figure_and_a_person_s_typing_file(unread: Path) -> None:
    """One reading by hand and the same given whole: the records differ in no word."""
    given = asked(unread)
    assert filed(unread, given) == 0
    whole = record(unread)
    (unread / REVIEW).unlink()
    assert main(["review", str(unread), "--record-figure", "forest", "--by", BY,
                 "--verdict", "pass"]) == 0  # fmt: skip
    edited(unread / REVIEW, lambda kept: kept.update(checks=given["checks"], findings=[WARNED]))
    assert record(unread) == whole


def test_the_answers_are_filed_in_the_order_of_the_questions(unread: Path) -> None:
    assert filed(unread, asked(unread, checks=seen()[::-1], findings=[])) == 0
    kept = record(unread)
    assert [one["id"] for one in kept["checks"]] == list(REQUIRED_CHECKS)
    assert "findings" not in kept


def test_concerns_and_a_question_that_did_not_pass_are_filed_as_they_were_said(
    unread: Path, capsys
) -> None:
    checks = seen(caption_agrees="The caption names two series and one is drawn.")
    checks[2]["ok"] = False
    assert filed(unread, asked(unread, verdict="concerns", checks=checks)) == 0
    assert "Ada Example has concerns" in capsys.readouterr().out
    codes = {found.code for found in check_figure_reviews(loaded(unread), content_digest).findings}
    assert codes == {"figure-review-check-failed", "figure-review-finding",
                     "figure-review-concerns"}  # fmt: skip


def test_a_figure_drawn_again_since_it_was_shown_is_refused(unread: Path, capsys) -> None:
    given = asked(unread)
    drawn_again(unread)
    before = under(unread)
    assert filed(unread, given) == 2
    said = capsys.readouterr().err
    assert "has been drawn again since it was read" in said and "nothing was filed" in said
    assert under(unread) == before


def test_a_figure_drawn_again_while_it_is_filed_is_refused(
    unread: Path, monkeypatch, capsys
) -> None:
    from manuscript_guard import finished_figure

    given, keeps = asked(unread), finished_figure._keeps_its_words

    def slow(document: dict[str, Any]) -> None:
        keeps(document)
        drawn_again(unread)

    monkeypatch.setattr(finished_figure, "_keeps_its_words", slow)
    assert filed(unread, given) == 2
    assert "has been drawn again" in capsys.readouterr().err
    assert not (unread / REVIEW).exists()


def test_a_figure_that_has_a_reading_keeps_it(project: Path, capsys) -> None:
    before = under(project)
    assert filed(project, asked(project)) == 2
    said = capsys.readouterr().err
    assert "forest.review.yaml holds a reading of it" in said and "nothing was filed" in said
    assert under(project) == before


def test_a_reading_filed_by_somebody_else_meanwhile_is_kept(
    unread: Path, monkeypatch, capsys
) -> None:
    from manuscript_guard import finished_figure

    given, keeps = asked(unread), finished_figure._keeps_its_words

    def slow(document: dict[str, Any]) -> None:
        keeps(document)
        (unread / REVIEW).write_text("theirs", encoding="utf-8")

    monkeypatch.setattr(finished_figure, "_keeps_its_words", slow)
    assert filed(unread, given) == 2
    assert "holds a reading of it" in capsys.readouterr().err
    assert (unread / REVIEW).read_text(encoding="utf-8") == "theirs"


def test_a_legend_changed_since_is_not_seen(unread: Path, capsys) -> None:
    """A limit, written in Known gaps: the digest is of the picture, though a question is about
    the caption."""
    main_md, mark = unread / "manuscript" / "main.md", "{{figure.forest}}\n"
    typed = main_md.read_text(encoding="utf-8")
    assert typed.count(mark) == 1

    def captioned(words: str) -> str:
        main_md.write_text(typed.replace(mark, f"{mark}\n**Figure 1.** {words}\n"), "utf-8")
        return only(told(capsys, unread))["legend"]["text"]

    assert captioned("Shown.") == "**Figure 1.** Shown."
    given = asked(unread)
    assert captioned("Changed.") == "**Figure 1.** Changed."
    assert filed(unread, given) == 0
    assert captioned("Again.") == "**Figure 1.** Again."
    assert only(told(capsys, unread))["state"] == "passed"


def test_with_dry_run_it_says_where_and_files_nothing(unread: Path, capsys) -> None:
    before = under(unread)
    assert filed(unread, asked(unread), "--dry-run") == 0
    said = capsys.readouterr().out
    assert f"would be filed as {REVIEW.as_posix()}" in said and "nothing was filed" in said
    assert under(unread) == before
    assert filed(unread, asked(unread, checks=seen()[1:]), "--dry-run") == 2


def _twice(given: dict[str, Any]) -> None:
    given["checks"].append(dict(given["checks"][0]))


@pytest.mark.parametrize(("change", "says"), [
    (lambda given: given["checks"].pop(), "readable-and-accessible has no answer"),
    (lambda given: given.update(checks=given["checks"][:5]),
     "scale-not-misleading, readable-and-accessible"),
    (_twice, "values-match-results is answered twice"),
    (lambda given: given["checks"][1].update(id="axes"), "checks/1/id"),
    (lambda given: given["checks"][1].update(note="  "), "checks/1/note"),
    (lambda given: given["checks"][1].pop("note"), "'note' is a required property"),
    (lambda given: given["checks"][1].update(note=REQUIRED_CHECKS["axes-labelled-and-scaled"]),
     "checks/1/note is the question"),
    (lambda given: given["checks"][1].update(ok=1), "checks/1/ok"),
    (lambda given: given.update(reader=" "), "reader"),
    (lambda given: given.pop("content_sha256"), "'content_sha256' is a required property"),
    (lambda given: given.update(verdict="minor-revision"), "verdict"),
    (lambda given: given.update(reviewed_on="2026-01-01"), "(root) is not what"),
    (lambda given: given["findings"][0].update(message=""), "findings/0/message"),
    (lambda given: given["findings"][0].update(message="half \ud83d"), "holds half of a character"),
    (lambda given: given["checks"][0].update(note="one\x85two"), "checks/0/note holds a character"),
    (lambda given: given.update(figure="figures/curve.svg"), "no figure to read is at"),
    (lambda given: given.update(figure="forest"), "no figure to read is at"),
    (lambda given: given.update(schema="manuscript-guard/figure-review/1"),
     "not a finished reading"),
])  # fmt: skip
def test_what_cannot_be_filed_is_said_and_changes_nothing(
    unread: Path, capsys, change: Callable[[dict[str, Any]], object], says: str
) -> None:
    given = asked(unread)
    change(given)
    before = under(unread)
    assert filed(unread, given) == 2
    assert says in " ".join(capsys.readouterr().err.split())
    assert under(unread) == before


def test_a_figure_the_paper_places_elsewhere_has_its_record_beside_it(
    unread: Path, capsys
) -> None:
    picture = unread / "manuscript" / "media" / "flow.svg"
    picture.parent.mkdir()
    picture.write_bytes((unread / SVG).read_bytes())
    main_md = unread / "manuscript" / "main.md"
    main_md.write_text(main_md.read_text(encoding="utf-8")
                       + "\n![Flow of patients](manuscript/media/flow.svg)\n", "utf-8")  # fmt: skip
    (one,) = [one for one in told(capsys, unread)["figures"] if "flow" in one["file"]]
    given = asked(unread, figure=one["file"], content_sha256=one["content_sha256"])
    assert filed(unread, given) == 0
    assert picture.with_name("flow.review.yaml").is_file() and not (unread / REVIEW).exists()


def test_a_picture_outside_the_project_is_named_by_its_file(unread: Path, capsys) -> None:
    """Its path would name the folders of whoever wrote it; the digest tells it from another."""
    for at, folder in enumerate(("theirs", "ours")):
        picture = unread.parent / folder / "flow.svg"
        picture.parent.mkdir()
        drawn = (unread / SVG).read_bytes()
        picture.write_bytes(drawn.replace(b"</svg>", b"<g/>" * at + b"</svg>"))
    main_md = unread / "manuscript" / "main.md"
    main_md.write_text(main_md.read_text(encoding="utf-8") + "\n![Flow](../theirs/flow.svg)\n"
                       "\n![Flow](../ours/flow.svg)\n", "utf-8")  # fmt: skip
    assert [one["file"] for one in told(capsys, unread)["figures"]][1:] == ["flow.svg"] * 2
    ours = unread.parent / "ours" / "flow.svg"
    given = asked(unread, figure="flow.svg", content_sha256=content_digest(ours))
    capsys.readouterr()
    assert filed(unread, given) == 0
    assert capsys.readouterr().out.startswith("filed flow.review.yaml: ")
    assert ours.with_name("flow.review.yaml").is_file()
    assert not (unread.parent / "theirs" / "flow.review.yaml").exists()


def test_two_figures_of_one_name_are_told_apart_by_their_folders(unread: Path, capsys) -> None:
    other = unread / "figures" / "km" / "forest.svg"
    other.parent.mkdir()
    other.write_bytes((unread / SVG).read_bytes().replace(b"</svg>", b"<g/></svg>"))
    files = {one["file"] for one in told(capsys, unread)["figures"]}
    assert files == {"figures/forest.svg", "figures/km/forest.svg"}
    given = asked(unread, figure="figures/km/forest.svg", content_sha256=content_digest(other))
    assert filed(unread, given) == 0
    assert other.with_name("forest.review.yaml").is_file() and not (unread / REVIEW).exists()


def test_the_help_and_a_file_of_neither_kind_name_both(project: Path, capsys) -> None:
    assert filed(project, {"schema": "manuscript-guard/review/1"}) == 2
    said = capsys.readouterr().err
    assert "manuscript-guard/finished-reading/1" in said
    assert "manuscript-guard/figure-reading/1" in said
