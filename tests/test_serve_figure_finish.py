"""`figure/finish`: a person's reading of a figure filed whole, for a front end."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("pygls")

from test_figures_told import REVIEW, drawn_again  # noqa: E402
from test_finished_figure import asked, record, seen, under  # noqa: E402
from test_serve import Serve  # noqa: E402

from manuscript_guard.confidential import MARK  # noqa: E402

WRONG, CHANGED = -32602, -32003


@pytest.fixture(scope="module")
def served() -> Iterator[Serve]:
    server = Serve()
    yield server
    server.end()


@pytest.fixture
def unread(project: Path) -> Path:
    (project / REVIEW).unlink()
    return project


def finish(served: Serve, project: Path, reading: Any, **more: Any) -> dict[str, Any]:
    return served.ask("figure/finish", folder=str(project), reading=reading, **more)


def test_a_reading_is_filed(served: Serve, unread: Path) -> None:
    before = under(unread)
    said = finish(served, unread, asked(unread), look=True)["result"]
    assert said == {"file": REVIEW.as_posix(), "filed": False, "earlier": None}
    assert under(unread) == before
    said = finish(served, unread, asked(unread))["result"]
    assert said == {"file": REVIEW.as_posix(), "filed": True, "earlier": None}
    assert record(unread)["checks"] == seen()
    said = finish(served, unread, asked(unread, reader="Ben Example"))["result"]
    kept = "figures/forest.earlier-1.review.yaml"
    assert said == {"file": REVIEW.as_posix(), "filed": True, "earlier": kept}
    assert (unread / kept).is_file() and record(unread)["reviewed_by"] == "Ben Example"


def test_a_figure_drawn_again_since_it_was_shown_is_refused(served: Serve, unread: Path) -> None:
    given = asked(unread)
    drawn_again(unread)
    before = under(unread)
    said = finish(served, unread, given)["error"]
    assert said["code"] == CHANGED and "has been drawn again" in said["message"]
    assert under(unread) == before


@pytest.mark.parametrize(("change", "says"), [
    (lambda given: given.update(reading=None), "not a finished reading"),
    (lambda given: given["reading"].update(schema="manuscript-guard/finished-reading/1"),
     "manuscript-guard/figure-reading/1"),
    (lambda given: given["reading"].pop("reader"), "'reader' is a required property"),
    (lambda given: given["reading"]["checks"].pop(), "has no answer"),
    (lambda given: given.update(look="yes"), "figure/finish takes `look`"),
    (lambda given: given.update(folder=3), "not a folder"),
])  # fmt: skip
def test_what_cannot_be_filed_is_said_and_changes_nothing(
    served: Serve, unread: Path, change: Callable[[dict[str, Any]], object], says: str
) -> None:
    before = under(unread)
    given = {"folder": str(unread), "reading": asked(unread)}
    change(given)
    said = served.ask("figure/finish", **given)["error"]
    assert said["code"] == WRONG and says in said["message"]
    assert under(unread) == before


def test_a_reading_of_a_figure_is_none_of_the_manuscript(served: Serve, unread: Path) -> None:
    said = served.ask("reading/finish", folder=str(unread), reading=asked(unread))["error"]
    assert said["code"] == WRONG and "manuscript-guard/finished-reading/1" in said["message"]


def test_nothing_is_filed_in_a_folder_marked_as_somebody_else_s_paper(
    served: Serve, unread: Path
) -> None:
    given = asked(unread)
    (unread / MARK).write_text("", encoding="utf-8")
    before = under(unread)
    said = finish(served, unread, given)["error"]
    assert said["code"] == WRONG and "marked as somebody else's paper" in said["message"]
    assert under(unread) == before


def test_the_words_are_in_no_error_and_no_log(unread: Path) -> None:
    server, typed = Serve(), "Words written to the authors alone."
    for change in ({"verdict": typed}, {"checks": [typed]}, {typed: 1}, {"findings": [typed]},
                   {"checks": [{"id": typed, "ok": True, "note": typed}]},
                   {"checks": seen(caption_agrees=typed)[1:]},
                   {"checks": seen(caption_agrees=typed + "\x85")}):  # fmt: skip
        said = finish(server, unread, asked(unread, **change))["error"]
        assert typed not in json.dumps(said), change
    assert "result" in finish(server, unread, asked(unread, checks=seen(caption_agrees=typed)))
    server.end()
    assert typed.encode() not in b"".join(server.said)
