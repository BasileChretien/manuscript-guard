"""`reading/finish`: a person's reading filed whole, for a front end, by the process one starts."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("pygls")

from test_finished_reading import FILED, PANEL, _asked, _record, _under  # noqa: E402
from test_review_quotes import loaded  # noqa: E402
from test_serve import Serve  # noqa: E402

from manuscript_guard.confidential import MARK  # noqa: E402
from manuscript_guard.gates.review import manuscript_digest, reading_digest  # noqa: E402

WRONG, CHANGED = -32602, -32003


@pytest.fixture(scope="module")
def served() -> Iterator[Serve]:
    server = Serve()
    yield server
    server.end()


def _finish(served: Serve, project: Path, reading: Any, **more: Any) -> dict[str, Any]:
    return served.ask("reading/finish", folder=str(project), reading=reading, **more)


def test_a_reading_is_filed_and_each_finding_said(served: Serve, project: Path) -> None:
    said = _finish(served, project, _asked(project))["result"]
    record = _record(project)
    assert said == {"file": FILED.as_posix(), "filed": True, "findings": [
        {"id": "r9-01", "quote": "found", "words": None},
        {"id": "r9-02", "quote": "found", "words": None},
        {"id": "r9-03", "quote": None, "words": None}], "not_printed": None}  # fmt: skip
    assert record["reading_sha256"] == reading_digest(record)


def test_a_reading_longer_than_a_command_line_is_filed(served: Serve, project: Path) -> None:
    findings = [{"severity": "minor", "finding": "Say how it was measured. " * 60}] * 40
    asked = _asked(project, findings=findings)
    assert len(json.dumps(asked)) > 32_767
    assert len(_finish(served, project, asked)["result"]["findings"]) == 40


def test_what_would_be_found_is_said_first(served: Serve, project: Path) -> None:
    before = _under(project)
    findings = [{"severity": "minor", "finding": "Which?", "quote": quote}
                for quote in ("hepatic injury", "Duplicate reports were removed")]  # fmt: skip
    said = _finish(served, project, _asked(project, findings=findings), look=True)["result"]
    assert said == {"file": FILED.as_posix(), "filed": False, "findings": [
        {"id": "r9-01", "quote": "too-short", "words": 2},
        {"id": "r9-02", "quote": "not-found", "words": None}], "not_printed": None}  # fmt: skip
    assert _under(project) == before


def test_a_text_that_cannot_be_printed_is_said(served: Serve, project: Path) -> None:
    """A quote with a printed number in it is then not found, and nobody could look for it."""
    asked = _asked(project)
    (project / "manuscript" / "notes.md").write_bytes("Caf\u00e9".encode("cp1252"))
    asked["manuscript_sha256"] = manuscript_digest(loaded(project))
    said = _finish(served, project, asked, look=True)["result"]
    assert said["not_printed"].startswith("the manuscript as the build prints it could not be made")


def test_a_text_changed_since_it_was_shown_is_refused(served: Serve, project: Path) -> None:
    before = _under(project)
    said = _finish(served, project, _asked(project, manuscript_sha256="0" * 64))["error"]
    assert said["code"] == CHANGED and "has changed since it was read" in said["message"]
    assert _under(project) == before


@pytest.mark.parametrize(("change", "says"), [
    (lambda given: given.update(reading=None), "not a finished reading"),
    (lambda given: given["reading"].pop("reader"), "'reader' is a required property"),
    (lambda given: given["reading"].update(summary="half \ud83d"), "summary holds half of a"),
    (lambda given: given["reading"].update(round=9.0), "round"),
    (lambda given: given.update(look="yes"), "takes `look`"),
    (lambda given: given.update(folder=3), "not a folder"),
])  # fmt: skip
def test_what_cannot_be_filed_is_said_and_changes_nothing(
    served: Serve, project: Path, change: Callable[[dict[str, Any]], object], says: str
) -> None:
    before = _under(project)
    given = {"folder": str(project), "reading": _asked(project)}
    change(given)
    said = served.ask("reading/finish", **given)["error"]
    assert said["code"] == WRONG and says in said["message"]
    assert _under(project) == before


def test_nothing_is_filed_in_a_folder_marked_as_somebody_else_s_paper(
    served: Serve, project: Path
) -> None:
    """A request does not pass the command line, where a marked folder is refused."""
    asked = _asked(project)
    (project / MARK).write_text("", encoding="utf-8")
    before = _under(project)
    for look in (False, True):
        said = _finish(served, project, asked, look=look)["error"]
        assert said["code"] == WRONG and "marked as somebody else's paper" in said["message"]
    assert _under(project) == before


def test_the_words_are_in_no_error_and_no_log(project: Path) -> None:
    server, typed = Serve(), "Words written to the authors alone."
    for change in ({"severity": typed}, {"finding": [typed]}, {"id": typed}, {typed: 1}):
        asked = _asked(project, findings=[{"severity": "minor", "finding": typed, **change}])
        assert typed not in json.dumps(_finish(server, project, asked)["error"])
    (project / PANEL).write_text(f"reviewers: [{typed}", encoding="utf-8")
    asked = _asked(project, findings=[{"severity": "minor", "finding": typed}])
    assert typed not in json.dumps(_finish(server, project, asked)["error"])
    (project / PANEL).unlink()
    assert "result" in _finish(server, project, asked)
    server.end()
    assert typed.encode() not in b"".join(server.said)
