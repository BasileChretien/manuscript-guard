"""`review --finished`: a person's reading, filed whole and sealed in one write.

By hand, `review --record` starts an empty record, its findings are typed into it, and `review
--seal` seals it. Here a program gives all of it at once: who read, as which reviewer, what they
were shown, and what they found. What is filed is what those two commands file.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml
from test_review_quotes import SUPPLEMENT, contained, loaded

from manuscript_guard.cli import main
from manuscript_guard.gates import check_review
from manuscript_guard.gates.review import file_digests, manuscript_digest, reading_digest

WHO, BY = "fresh-reader", "Ada Example"
FILED = Path("review", "round-9", "fresh-reader.ada-example.yaml")
PANEL = Path("review", "panel-9.yaml")


def _asked(root: Path, **more: Any) -> dict[str, Any]:
    return {
        "schema": "manuscript-guard/finished-reading/1", "round": 9, "reviewer": WHO,
        "reader": BY, "remit": "the manuscript as it stands",
        "manuscript_sha256": manuscript_digest(loaded(root)),
        "verdict": "major-revision", "summary": "The case definition is missing.",
        "findings": [
            {"severity": "major", "where": "Results", "quote": contained(root),
             "finding": "The counts do not say how duplicates were handled."},
            {"severity": "minor", "quote": SUPPLEMENT, "finding": "Move it."},
            {"severity": "comment", "finding": "Well written."},
        ], **more,
    }  # fmt: skip


def _file(root: Path, asked: Any, *options: str) -> int:
    given = root.parent / "reading.json"
    given.write_text(json.dumps(asked), encoding="utf-8")
    return main(["review", str(root), "--finished", str(given), *options])


def _record(root: Path) -> dict[str, Any]:
    return yaml.safe_load((root / FILED).read_text(encoding="utf-8"))


def _under(root: Path) -> dict[str, bytes]:
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in (root / "review").rglob("*") if path.is_file()}  # fmt: skip


def test_a_reading_is_filed_whole_and_sealed(project: Path, capsys) -> None:
    asked = _asked(project)
    assert _file(project, asked) == 0
    said, record = capsys.readouterr().out, _record(project)
    assert FILED.as_posix() in said and "sealed" in said and "2 found" in said
    assert (record["reviewer"], record["reader"], record["reviewed_by"]) == (WHO, BY, BY)
    assert record["round"] == 9 and record["verdict"] == "major-revision"
    assert record["summary"] == asked["summary"] and "provenance" not in record
    assert record["manuscript_sha256"] == asked["manuscript_sha256"]
    assert record["file_sha256"] == file_digests(loaded(project))
    assert [one["id"] for one in record["findings"]] == ["r9-01", "r9-02", "r9-03"]
    assert [{key: value for key, value in one.items() if key != "id"}
            for one in record["findings"]] == asked["findings"]  # fmt: skip
    assert record["quotes"]["anchored"] == ["r9-01", "r9-02"]
    assert record["quotes"]["unanchored"] == []
    assert record["reading_sha256"] == reading_digest(record)
    panel = yaml.safe_load((project / PANEL).read_text(encoding="utf-8"))
    assert panel["reviewers"][-1] == {"id": WHO, "remit": asked["remit"], "readers": [BY]}


def test_it_is_what_record_and_seal_file(project: Path) -> None:
    """One reading by hand and the same given whole: the records differ in no word."""
    asked = _asked(project)
    assert _file(project, asked) == 0
    whole = _record(project)
    (project / FILED).unlink()
    assert main(["review", str(project), "--record", WHO, "--round", "9", "--reading", BY,
                 "--verdict", asked["verdict"], "--summary", asked["summary"]]) == 0  # fmt: skip
    document = _record(project)
    document["findings"] = whole["findings"]
    (project / FILED).write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")
    assert main(["review", str(project), "--seal", WHO, "--round", "9", "--reading", BY]) == 0
    assert _record(project) == whole


def test_the_check_counts_it_and_a_word_changed_after_is_reported(project: Path) -> None:
    assert _file(project, _asked(project)) == 0
    said = [found for found in check_review(loaded(project)).findings
            if "fresh-reader" in found.message]  # fmt: skip
    assert "reading-altered" not in {found.code for found in said}
    assert "reading-missing" not in {found.code for found in said}
    text = (project / FILED).read_text(encoding="utf-8")
    (project / FILED).write_text(text.replace("severity: major", "severity: minor"),
                                 encoding="utf-8")  # fmt: skip
    assert "reading-altered" in {found.code for found in check_review(loaded(project)).findings}


def test_a_text_changed_since_it_was_shown_is_refused(project: Path, capsys) -> None:
    asked, main_md = _asked(project), project / "manuscript" / "main.md"
    main_md.write_bytes(main_md.read_bytes() + b"\nOne more sentence.\n")
    before = _under(project)
    assert _file(project, asked) == 2
    said = capsys.readouterr().err
    assert "has changed since it was read" in said and "nothing was filed" in said
    assert _under(project) == before


def test_a_text_changed_while_it_is_filed_is_refused(project: Path, monkeypatch, capsys) -> None:
    """The quotes are looked for in the files, which takes a while: another program's save in
    that time would be read in part, and said to be what the person read."""
    from manuscript_guard import finished_reading

    asked, main_md = _asked(project), project / "manuscript" / "main.md"
    looked = finished_reading._quotes_read

    def slow(*given: Any, **named: Any) -> Any:
        found = looked(*given, **named)
        main_md.write_bytes(main_md.read_bytes() + b"\nOne more sentence.\n")
        return found

    monkeypatch.setattr(finished_reading, "_quotes_read", slow)
    assert _file(project, asked) == 2
    assert "has changed since it was read" in capsys.readouterr().err
    assert not (project / FILED).exists()


def test_a_text_changed_while_the_panel_is_waited_for_is_refused(
    project: Path, monkeypatch, capsys
) -> None:
    from manuscript_guard import record

    asked, main_md = _asked(project), project / "manuscript" / "main.md"
    before, lock = _under(project), record.panel_lock

    def waited(panel: Path) -> Any:
        main_md.write_bytes(main_md.read_bytes() + b"\nOne more sentence.\n")
        return lock(panel)

    monkeypatch.setattr(record, "panel_lock", waited)
    assert _file(project, asked) == 2
    assert "has changed since it was read" in capsys.readouterr().err
    assert _under(project) == before


def test_a_panel_another_program_is_writing_is_not_written(
    project: Path, monkeypatch, capsys
) -> None:
    from manuscript_guard import record

    monkeypatch.setattr(record, "LOCK_WAIT_SECONDS", 0.2)
    lock = project / PANEL.with_name(PANEL.name + ".lock")
    lock.write_text("", encoding="utf-8")
    before = _under(project)
    assert _file(project, _asked(project)) == 2
    assert "is being written by another" in capsys.readouterr().err
    assert _under(project) == before


def test_a_reading_is_filed_once(project: Path, capsys) -> None:
    assert _file(project, _asked(project)) == 0
    before = _under(project)
    assert _file(project, _asked(project, verdict="pass", findings=[])) == 2
    assert "already" in capsys.readouterr().err and _under(project) == before


def test_what_would_be_found_is_said_and_nothing_filed(project: Path, capsys) -> None:
    """A seal cannot be taken back, so a program can ask first."""
    before = _under(project)
    asked = _asked(project, findings=[
        {"severity": "minor", "quote": "hepatic injury", "finding": "Say which."},
        {"severity": "minor", "quote": "Duplicate reports were removed", "finding": "How?"},
        {"severity": "minor", "quote": "# Discussion", "finding": "Too long."},
    ])  # fmt: skip
    assert _file(project, asked, "--dry-run") == 0
    said = capsys.readouterr().out
    assert "1 found" in said and "1 not (r9-02)" in said and "r9-01: 2 words, 4 needed" in said
    assert "nothing was filed" in said and _under(project) == before


def test_a_reader_listed_in_another_spelling_keeps_the_panel_s(project: Path) -> None:
    (project / PANEL).write_text(
        "# Agreed with Ada.\nschema: manuscript-guard/panel/1\nround: 9\n"
        "opened_on: 2026-12-01\nreviewers:\n"
        f"  - id: {WHO}\n    remit: the text\n    readers: [Dr. Ada Example]   # by mail\n",
        encoding="utf-8")  # fmt: skip
    before = (project / PANEL).read_bytes()
    asked = _asked(project, reader="dr ada example")
    del asked["remit"]
    assert _file(project, asked) == 0
    filed = project / "review" / "round-9" / "fresh-reader.dr-ada-example.yaml"
    record = yaml.safe_load(filed.read_text(encoding="utf-8"))
    assert record["reader"] == record["reviewed_by"] == "Dr. Ada Example"
    assert (project / PANEL).read_bytes() == before


@pytest.mark.parametrize("words", [
    "One.\n\n  Two: # not a remark\n- three", "\"Quoted\" and 'so' {{results.ror.point}}",
    "2026-12-01", "no", "\u7d71\u8a08 \u2265 3 \u2014 \u00e9tude", "a\tb\x0bc", "x" * 5000,
])  # fmt: skip
def test_the_words_are_kept_as_they_were_typed(project: Path, words: str) -> None:
    asked = _asked(project, summary=words, findings=[{"severity": "minor", "finding": words}])
    assert _file(project, asked) == 0
    record = _record(project)
    assert (record["summary"], record["findings"][0]["finding"]) == (words, words)


def test_a_reader_who_found_nothing_is_filed(project: Path) -> None:
    asked = _asked(project, verdict="pass", findings=[])
    del asked["summary"]
    assert _file(project, asked) == 0
    record = _record(project)
    assert record["findings"] == [] and "summary" not in record and "quotes" not in record


def _drop(key: str) -> Callable[[dict[str, Any]], object]:
    return lambda asked: asked.pop(key)


def _finding(**change: Any) -> Callable[[dict[str, Any]], object]:
    return lambda asked: asked["findings"][1].update(change)


TOLD = "Words only the authors may read."


@pytest.mark.parametrize(("change", "says"), [
    (lambda asked: asked.update(schema="another"), "not a finished reading"),
    (_drop("reader"), "'reader' is a required property"),
    (_drop("manuscript_sha256"), "'manuscript_sha256' is a required property"),
    (_drop("findings"), "'findings' is a required property"),
    (lambda asked: asked.update(verdict=TOLD), "verdict"),
    (lambda asked: asked.update(round=0), "round"),
    (lambda asked: asked.update(round=99), "round 99 cannot begin: the last is round 14"),
    (lambda asked: asked.update(round=True), "round"),
    (lambda asked: asked.update(round=9.0), "round"),
    (lambda asked: asked.update(reviewer="../" + TOLD), "reviewer"),
    (lambda asked: asked.update(reader=" "), "reader"),
    (lambda asked: asked.update(reader="..."), "a letter or a digit"),
    (lambda asked: asked.update(reviewer="somebody-new", remit=""), "look at"),
    (_finding(severity=TOLD), "findings/1/severity"),
    (_finding(finding="  "), "findings/1/finding"),
    (_finding(finding=[TOLD]), "findings/1/finding"),
    (_finding(id="r9-07"), "findings/1"),
    (_finding(resolution=TOLD), "findings/1"),
    (_finding(finding=TOLD + "\u0085And more."), "findings/1/finding"),
    (lambda asked: asked.update(summary=TOLD + "\u0085And more."), "summary"),
    (lambda asked: asked.update(summary=TOLD + chr(0xD83D)), "summary holds half of a character"),
    (lambda asked: asked.update(reader=BY + chr(0xD83D)), "reader holds half of a character"),
    (_finding(finding=TOLD + chr(0xD83D)), "findings/1/finding holds half of a character"),
])  # fmt: skip
def test_what_cannot_be_filed_is_said_by_its_place_and_changes_nothing(
    project: Path, capsys, change: Callable[[dict[str, Any]], object], says: str
) -> None:
    """The place is said and never the words: a program's log would keep them."""
    asked, before = _asked(project), _under(project)
    change(asked)
    assert _file(project, asked) == 2
    printed = capsys.readouterr()
    assert says in printed.err and TOLD not in printed.err + printed.out
    assert "Traceback" not in printed.err and _under(project) == before


def test_a_file_that_is_not_there_is_said(project: Path, capsys) -> None:
    assert main(["review", str(project), "--finished", str(project / "none.json")]) == 2
    said = capsys.readouterr().err
    assert "none.json" in said and "Traceback" not in said


@pytest.mark.parametrize("given", ["[]", "3", "not: [closed", "", "\ufeff{}"])
def test_a_file_that_is_no_reading_is_refused(project: Path, capsys, given: str) -> None:
    file = project.parent / "reading.yaml"
    file.write_text(given, encoding="utf-8")
    before = _under(project)
    assert main(["review", str(project), "--finished", str(file)]) == 2
    assert "manuscript-guard:" in capsys.readouterr().err and _under(project) == before


@pytest.mark.parametrize("options", [
    ("--record", WHO), ("--seal", WHO), ("--round", "9"), ("--verdict", "pass"),
    ("--by", "Bo"), ("--reading", "Bo"), ("--remit", "x"), ("--summary", "x"), ("--design",),
    ("--run",), ("--json",), ("--files",), ("--submission",), ("--suggestions",),
    ("--answer", "R1-01"), ("--done", "x"), ("--place", "1"), ("--panel",), ("--figures",),
])  # fmt: skip
def test_it_goes_with_nothing_the_file_says(
    project: Path, capsys, options: tuple[str, ...]
) -> None:
    before = _under(project)
    assert _file(project, _asked(project), *options) == 2
    assert "--finished" in capsys.readouterr().err and _under(project) == before
