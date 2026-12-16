"""Reading the same text once in one run (`text/once.py`): a function marked `read_once`
answers each set of arguments once inside `texts_once`, and as written outside it."""

from __future__ import annotations

import contextlib
from pathlib import Path

import pytest

from manuscript_guard.text import once
from manuscript_guard.text.once import read_once, texts_once


def _counted():
    """A marked function that says how often it was really called."""
    calls: list[tuple] = []

    @read_once
    def spans(text: str, begin: int = 0, *, fences: list | None = None) -> list[int]:
        calls.append((text, begin, fences))
        return [begin, len(text)]

    return spans, calls


def test_a_marked_function_answers_once_inside_a_run_and_each_time_outside() -> None:
    spans, calls = _counted()
    spans("text")
    spans("text")
    assert len(calls) == 2
    with texts_once():
        assert spans("text") == [0, 4]
        assert spans("text") == [0, 4]
        assert spans("other") == [0, 5]
    assert len(calls) == 4


def test_what_a_run_learnt_ends_with_it() -> None:
    spans, calls = _counted()
    with texts_once():
        spans("text")
    with texts_once():
        spans("text")
    assert len(calls) == 2


def test_a_run_inside_another_is_part_of_it() -> None:
    spans, calls = _counted()
    with texts_once():
        spans("text")
        with texts_once():
            spans("text")
        spans("text")
    assert len(calls) == 1


def test_the_run_is_entered_as_a_decorator_too() -> None:
    spans, calls = _counted()

    @texts_once()
    def gate() -> None:
        spans("text")
        spans("text")

    gate()
    gate()
    assert len(calls) == 2


def test_every_argument_is_part_of_the_question() -> None:
    spans, calls = _counted()
    with texts_once():
        spans("text")
        spans("text", 1)
        spans("text", begin=1)
        spans("text", fences=[(0, 1)])
        spans("text", fences=((0, 1),))
        spans("text", fences=[(0, 1)])
    # A list is never taken for a tuple holding the same, and a keyword argument is asked
    # apart from the same value given by place: the second is a question asked again, never
    # a wrong answer.
    assert [call[1:] for call in calls] == [
        (0, None), (1, None), (1, None), (0, [(0, 1)]), (0, ((0, 1),))]  # fmt: skip


def test_equal_arguments_of_other_types_are_asked_apart() -> None:
    """A subclass of str is not taken for a str, nor True for 1: a function that hands back
    what it was given, or reads its type, answers each as written."""
    from manuscript_guard.text.blocks import Unprinted
    from manuscript_guard.text.placeholders import _without_comments

    spans, calls = _counted()
    with texts_once():
        spans("text", True)
        spans("text", 1)
        assert type(_without_comments(Unprinted("Methods"))) is Unprinted
        assert type(_without_comments("Methods")) is str
    assert [call[1] for call in calls] == [True, 1]


def test_scannable_answers_with_and_without_the_metadata_apart() -> None:
    from manuscript_guard.text.blocks import scannable

    text = "Intro\n\n---\nkey: 1\n...\n\nMore\n"
    with texts_once():
        kept = scannable(text, metadata=False)
        blanked = scannable(text)
    assert kept == scannable(text, metadata=False)
    assert blanked == scannable(text)
    assert kept != blanked


def test_a_list_is_handed_out_as_a_copy() -> None:
    spans, _calls = _counted()
    with texts_once():
        first = spans("text")
        first.append(99)
        first[0] = -1
        assert spans("text") == [0, 4]


def test_a_list_in_a_tuple_is_handed_out_as_a_copy() -> None:
    from manuscript_guard.text.placeholders import parse

    text = "The odds were {{ results.or }} and {{ results.ci }}, not {{ val.x }}.\n"
    with texts_once():
        found, errors = parse(text)
        found.clear()
        errors.append(("made up", 1, 1))
        again, errors_again = parse(text)
    assert [placeholder.key for placeholder in again] == ["or", "ci"]
    assert errors_again == [("{{ val.x }}", 57, 1)]


def test_an_argument_that_cannot_be_hashed_calls_the_function() -> None:
    calls: list[dict] = []

    @read_once
    def reads(text: str, options: dict) -> str:
        calls.append(options)
        return text

    with texts_once():
        reads("text", {"a": 1})
        reads("text", {"a": 1})
    assert len(calls) == 2


def test_an_error_is_never_kept() -> None:
    calls: list[str] = []

    @read_once
    def fails(text: str) -> str:
        calls.append(text)
        raise ValueError(text)

    with texts_once():
        for _ in range(2):
            with pytest.raises(ValueError):
                fails("text")
    assert len(calls) == 2


def test_a_function_forgets_its_oldest_answer_past_the_bound(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(once, "KEPT", 2)
    spans, calls = _counted()
    with texts_once():
        for text in ("a", "b", "c", "c", "b", "a"):
            spans(text)
    assert [call[0] for call in calls] == ["a", "b", "c", "a"]


# ------------------------------------------------------------------------- where runs open


def _spied_run(monkeypatch: pytest.MonkeyPatch, module: object, name: str) -> list[bool]:
    """Whether a run was open each time `module.name` was called."""
    seen: list[bool] = []
    real = getattr(module, name)

    def spy(*args, **kwargs):
        seen.append(once._RUN.get() is not None)
        return real(*args, **kwargs)

    monkeypatch.setattr(module, name, spy)
    return seen


def test_a_check_reads_inside_one_run(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from manuscript_guard import running

    seen = _spied_run(monkeypatch, running, "load_project")
    running.gate_run(project)
    assert seen == [True]
    assert once._RUN.get() is None


def test_an_audit_reads_inside_one_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from manuscript_guard import audit as auditing
    from manuscript_guard.auditing import gates

    paper = tmp_path / "paper.md"
    paper.write_text("# Results\n\nThe odds ratio was 2.31 (95% CI 1.80 to 2.96).\n",
                     encoding="utf-8")  # fmt: skip
    seen = _spied_run(monkeypatch, auditing, "mask")
    auditing.audit([paper], None)
    assert seen and all(seen)
    seen_gates = _spied_run(monkeypatch, gates, "_stage")
    gates.run_gates(paper)
    assert seen_gates == [True]
    assert once._RUN.get() is None


def test_a_comparison_reads_inside_one_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Both versions are read, and the newer audited, in the one run `compare` opens."""
    from manuscript_guard.comparing import report

    old, new = tmp_path / "v1.md", tmp_path / "v2.md"
    old.write_text("# Results\n\nThe odds ratio was 2.31.\n", encoding="utf-8")
    new.write_text("# Results\n\nThe odds ratio was 2.13.\n", encoding="utf-8")
    seen = _spied_run(monkeypatch, report, "read_version")
    runs: list[object] = []
    real_audit = report._audit

    def audited(version):
        runs.append(once._RUN.get())
        return real_audit(version)

    monkeypatch.setattr(report, "_audit", audited)
    report.compare(old, new)
    assert seen == [True, True]
    assert runs and all(run is not None and run is runs[0] for run in runs)
    assert once._RUN.get() is None


def test_a_check_says_the_same_with_and_without_the_run(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What every gate reports, read once in the run and read afresh each time it asks."""
    from manuscript_guard import running

    once_each = running.gate_run(project)[0].to_json()
    monkeypatch.setattr(running, "texts_once", contextlib.nullcontext)
    afresh = running.gate_run(project)[0].to_json()
    assert once_each == afresh
