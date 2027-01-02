"""`respond --json`: where each revision round stands, for a program that shows it.

What it says is G13's and G2's, and never its own: each finding `check` gives of a round is
beside the round, the point or the claim it is about, and none is anywhere else.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
import yaml

from manuscript_guard.cli import main

NEW = "A case was a first report of the drug with the event."


def _note(root: Path) -> Path:
    return root / "revision" / "round-1.yaml"


def _answers(root: Path, reviewers: list[dict]) -> None:
    document = yaml.safe_load(_note(root).read_text(encoding="utf-8"))
    document["reviewers"] = reviewers
    _note(root).write_text(yaml.safe_dump(document, sort_keys=False, allow_unicode=True),
                           encoding="utf-8", newline="\n")  # fmt: skip


def _opened(root: Path, *points: dict) -> None:
    """Round 1 of the paper, opened, then one sentence written in it, and these points of one
    reviewer."""
    assert main(["respond", str(root), "--open"]) == 0
    text = root / "manuscript" / "main.md"
    text.write_text(text.read_text(encoding="utf-8") + f"\n{NEW}\n", encoding="utf-8", newline="\n")
    if points:
        _answers(root, [{"id": "reviewer-1", "points": list(points)}])


def _point(name: str, response: str = "", **more: object) -> dict:
    return {"id": name, "comment": f"The words of {name}.", "response": response, **more}


def _said(root: Path, capsys, *options: str) -> tuple[int, dict]:
    capsys.readouterr()
    status = main(["respond", str(root), "--json", *options])
    return status, json.loads(capsys.readouterr().out)


def _points(said: dict) -> dict[str, dict]:
    return {point["id"]: point for one in said["rounds"] for by in one["reviewers"]
            for point in by["points"]}  # fmt: skip


def _codes(part: dict) -> list[str]:
    return [one["code"] for one in part["findings"]]


def test_each_point_is_given_with_its_state_and_what_is_found_of_it(project: Path, capsys) -> None:
    _opened(
        project,
        _point("1.1"),
        _point("1.2", "We have added it.", changed=[{"kind": "text", "quote": NEW}]),
        _point("1.3", "We have done both.", changed=[
            {"kind": "text", "quote": NEW}, {"kind": "text", "quote": "Never written."}]),
        _point("1.4", "Done."),
        _point("1.5", "We have not.", rebutted="It would answer another question."),
        _point("1.6", "The ratio is now 7.31.", rebutted="As above."),
    )  # fmt: skip
    status, said = _said(project, capsys)
    assert status == 0 and said["ok"] and not said["complete"] and not said["submission"]
    points = _points(said)
    assert {name: point["state"] for name, point in points.items()} == {
        "1.1": "unanswered", "1.2": "answered", "1.3": "refused", "1.4": "refused",
        "1.5": "answered", "1.6": "refused"}  # fmt: skip
    assert said["counts"] == {"rounds": 1, "points": 6, "unanswered": 1, "answered": 2,
                              "refused": 3}  # fmt: skip
    assert _codes(points["1.1"]) == ["point-unanswered"]
    # The claim that does not hold is told from the one beside it that does.
    assert _codes(points["1.3"]) == []
    assert [_codes(claim) for claim in points["1.3"]["claims"]] == [[], ["quoted-text-absent"]]
    assert _codes(points["1.4"]) == ["response-claims-nothing"]
    assert _codes(points["1.6"]) == ["reply-unbound-number"]
    assert points["1.5"]["rebutted"] == "It would answer another question."
    assert points["1.2"]["comment"] == "The words of 1.2."


def _parts(said: dict) -> list[tuple[str, dict]]:
    """Each round, point and claim, with the words by which a finding of it names it."""
    parts = []
    for one in said["rounds"]:
        parts.append((f"round {one['round']}", one))
        for by in one["reviewers"]:
            for point in by["points"]:
                name = f"round {one['round']}, {by['id']} point {point['id']}"
                parts += [(name, part) for part in (point, *point["claims"])]
    return parts


@pytest.mark.parametrize("stage", ["drafting", "submission"])
def test_every_finding_of_check_on_a_round_is_there_once_and_no_other(
    project: Path, capsys, stage: str
) -> None:
    """With the key, the words and the severity `check --json` gives it, at the stage both are
    held to, and in the round and the point it names: two rounds of two reviewers, each with a
    point of the same number."""
    points = [
        _point("1.1"),
        _point("1.2", "TODO: the ratio is 7.31.",
               changed=[{"kind": "text", "quote": "Never written.", "note": "It is 8.42."}]),
        _point("1.3", "TODO: {{results.no.such}}.",
               changed=[{"kind": "analysis", "name": "no.py"}]),
    ]  # fmt: skip
    for number in (1, 2):
        assert main(["respond", str(project), "--open"]) == 0
        note = project / "revision" / f"round-{number}.yaml"
        document = yaml.safe_load(note.read_text(encoding="utf-8"))
        document["reviewers"] = [{"id": "reviewer-1", "points": points},
                                 {"id": "reviewer-2", "points": points[number:]}]  # fmt: skip
        note.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")
    (project / "revision" / "round-1" / "submitted" / "main.md").write_text("Other.\n")
    status, said = _said(project, capsys, *(["--submission"] if stage == "submission" else []))
    assert status == 1 and not said["ok"]
    parts = _parts(said)
    for name, part in parts:
        for finding in part["findings"]:
            named = tuple(name + after for after in " :,")
            assert finding["gate"] != "G13" or finding["message"].startswith(named), finding
    found = [finding for _name, part in parts for finding in part["findings"]]
    main(["check", str(project), "--json", "--stage", stage])
    notes = [str(project / "revision" / f"round-{number}.yaml") for number in (1, 2)]
    of_check = [finding for finding in json.loads(capsys.readouterr().out)["findings"]
                if finding["gate"] == "G13" or finding["path"] in notes]  # fmt: skip
    as_text = [sorted(json.dumps(one, sort_keys=True) for one in listed)
               for listed in (found, of_check)]  # fmt: skip
    assert as_text[0] == as_text[1]
    assert {"submitted-copy-altered"} == set(_codes(said["rounds"][0]))
    assert "fail" in {finding["severity"] for finding in found}
    assert len(found) >= 20


def test_submission_moves_the_severity_and_no_state(project: Path, capsys) -> None:
    _opened(project, _point("1.1"), _point("1.2", "Done."))
    status, plain = _said(project, capsys)
    assert status == 0
    held, strict = _said(project, capsys, "--submission")
    assert held == 1 and not strict["ok"] and strict["submission"]
    states = [{name: point["state"] for name, point in _points(one).items()}
              for one in (plain, strict)]  # fmt: skip
    assert states[0] == states[1] == {"1.1": "unanswered", "1.2": "refused"}
    severities = [{finding["severity"] for point in _points(one).values()
                   for finding in point["findings"]} for one in (plain, strict)]  # fmt: skip
    assert severities == [{"warn"}, {"fail"}]


def test_a_round_is_not_opened_under_a_stage_that_is_none(project: Path, capsys) -> None:
    """It was, and then no object was printed: a program that tried again opened a second
    round (review of #1308)."""
    paper = project / "paper.yaml"
    text = "".join(line for line in paper.read_text(encoding="utf-8").splitlines(keepends=True)
                   if not line.startswith("stage:"))  # fmt: skip
    paper.write_text(text + "stage: review\n", encoding="utf-8", newline="\n")
    assert main(["respond", str(project), "--open", "--json"]) == 2
    assert capsys.readouterr().out == ""
    assert not (project / "revision").exists()


def test_a_paper_whose_stage_is_submission_is_held_to_one(project: Path, capsys) -> None:
    """As `check` holds it, with no option given."""
    _opened(project, _point("1.1"))
    paper = project / "paper.yaml"
    text = "".join(line for line in paper.read_text(encoding="utf-8").splitlines(keepends=True)
                   if not line.startswith("stage:"))  # fmt: skip
    paper.write_text(text + "stage: submission\n", encoding="utf-8", newline="\n")
    status, said = _said(project, capsys)
    (point,) = _points(said).values()
    assert [finding["severity"] for finding in point["findings"]] == ["fail"]
    assert status == 1 and said["submission"] and not said["ok"]


def test_a_round_is_complete_once_every_point_is_answered_and_none_refused(
    project: Path, capsys
) -> None:
    good = _point("1.1", "We have added it.", changed=[{"kind": "text", "quote": NEW}])
    _opened(project, good)
    assert _said(project, capsys)[1]["complete"]
    _answers(project, [{"id": "reviewer-1", "points": [good, _point("1.2")]}])
    assert not _said(project, capsys)[1]["complete"]


def test_alone_it_reads_and_writes_nothing(project: Path, capsys) -> None:
    _opened(project, _point("1.1"))
    before = {path: path.read_bytes() for path in project.rglob("*") if path.is_file()}
    _said(project, capsys)
    after = {path: path.read_bytes() for path in project.rglob("*") if path.is_file()}
    cache = project / "build" / ".cache"
    assert {path: data for path, data in after.items() if cache not in path.parents} == {
        path: data for path, data in before.items() if cache not in path.parents}  # fmt: skip


def test_a_note_changed_while_it_is_read_is_not_given_the_digest_it_then_has(
    project: Path, capsys, monkeypatch
) -> None:
    from manuscript_guard.answering import told

    _opened(project, _point("1.1"))
    before = hashlib.sha256(_note(project).read_bytes()).hexdigest()
    read = told.read_rounds

    def changed_after(*given, **options):
        found = read(*given, **options)
        with _note(project).open("a", encoding="utf-8", newline="\n") as note:
            note.write("# written by another program\n")
        return found

    monkeypatch.setattr(told, "read_rounds", changed_after)
    assert _said(project, capsys)[1]["rounds"][0]["digest"] == before


def test_a_note_that_cannot_be_read_is_named_in_a_sentence(
    project: Path, capsys, monkeypatch
) -> None:
    """Held by another program, or with no right to it: what `check` says of any such file,
    and not the sentence for an error nobody foresaw."""
    from manuscript_guard import text_files

    _opened(project, _point("1.1"))
    read = Path.read_bytes

    def held(path: Path) -> bytes:
        if path.name == "round-1.yaml":
            raise PermissionError(13, "Permission denied")
        return read(path)

    monkeypatch.setattr(text_files, "_PAUSE", 0)
    monkeypatch.setattr(Path, "read_bytes", held)
    capsys.readouterr()
    assert main(["respond", str(project), "--json"]) == 2
    printed = capsys.readouterr()
    assert not printed.out and "round-1.yaml: cannot read: Permission denied" in printed.err


def test_with_no_round_it_says_there_is_none(project: Path, capsys) -> None:
    status, said = _said(project, capsys)
    assert status == 1 and not said["ok"] and not said["complete"] and said["rounds"] == []


def test_opening_a_round_says_the_round_and_leaves_its_sentences_aside(
    project: Path, capsys
) -> None:
    capsys.readouterr()
    assert main(["respond", str(project), "--open", "--json"]) == 0
    printed = capsys.readouterr()
    (one,) = json.loads(printed.out)["rounds"]
    assert "opened revision/round-1.yaml" in printed.err
    assert one["file"] == "revision/round-1.yaml" and one["readable"]
    assert one["digest"] == hashlib.sha256(_note(project).read_bytes()).hexdigest()
    assert one["sent"] == {"folder": "revision/round-1/submitted", "kept": True,
                           "document": None, "files": []}  # fmt: skip


def test_a_round_that_cannot_be_opened_is_not_ok(project: Path, tmp_path: Path, capsys) -> None:
    """The exit status is the command's, whatever the rounds there say."""
    capsys.readouterr()
    empty = tmp_path / "empty"
    empty.mkdir()
    status = main(["respond", str(project), "--open", "--sent", str(empty), "--json"])
    printed = capsys.readouterr()
    said = json.loads(printed.out)
    assert status == 2 and not said["ok"] and said["rounds"] == []
    assert "holds no paper.yaml" in printed.err


def test_a_round_of_another_shape_is_said_not_readable(project: Path, capsys) -> None:
    """An id typed without its quotation marks is a number, and none of the points is read."""
    _opened(project, _point("1.1"))
    text = _note(project).read_text(encoding="utf-8").replace("id: '1.1'", "id: 1.1")
    _note(project).write_text(text, encoding="utf-8", newline="\n")
    status, said = _said(project, capsys)
    (one,) = said["rounds"]
    assert not one["readable"] and one["reviewers"] == []
    assert [found["severity"] for found in one["findings"]] == ["fail"]
    assert status == 1 and not said["ok"] and not said["complete"]


NO_YAML = "round: 1\n  journal: [\n"


def _of_g13(root: Path, capsys) -> list[tuple[str, str]]:
    capsys.readouterr()
    main(["check", str(root), "--json"])
    return [(one["code"], one["message"]) for one in json.loads(capsys.readouterr().out)["findings"]
            if one["gate"] == "G13"]  # fmt: skip


def test_a_note_that_is_no_yaml_is_said_and_the_other_rounds_are_told(
    project: Path, capsys
) -> None:
    """The page of a program had nothing on it for one note typed wrong (review of #1308)."""
    _opened(project, _point("1.1", "No.", rebutted="It was planned."))
    assert main(["respond", str(project), "--open"]) == 0
    _note(project).write_text(NO_YAML, encoding="utf-8", newline="\n")
    status, said = _said(project, capsys)
    spoiled, other = said["rounds"]
    assert status == 1 and not said["ok"] and not said["complete"]
    assert not spoiled["readable"] and spoiled["reviewers"] == [] and spoiled["journal"] is None
    assert spoiled["digest"] == hashlib.sha256(NO_YAML.encode()).hexdigest()
    assert other["readable"] and other["round"] == 2 and other["reviewers"]
    # What `check` says of it, which stops there.
    (one,) = spoiled["findings"]
    assert one["severity"] == "fail" and "round-1.yaml: cannot parse" in one["message"]
    assert _of_g13(project, capsys) == [(one["code"], one["message"])]


def test_a_note_that_is_not_utf_8_is_said_too(project: Path, capsys) -> None:
    _opened(project, _point("1.1"))
    _note(project).write_bytes(_note(project).read_bytes() + b"# caf\xe9\n")
    status, said = _said(project, capsys)
    (one,) = said["rounds"]
    assert status == 1 and not one["readable"]
    assert "round-1.yaml: cannot read as UTF-8" in one["findings"][0]["message"]


def test_a_copy_that_cannot_be_read_and_a_claim_needs_leaves_an_answer(
    project: Path, capsys
) -> None:
    """Saved again as Latin-1, and this claim is held to it."""
    _opened(project, _point("1.1", "Done.", changed=[{"kind": "text", "quote": NEW}]))
    (project / "revision" / "round-1" / "submitted" / "main.md").write_bytes(b"caf\xe9")
    status, said = _said(project, capsys)
    (one,) = said["rounds"]
    assert status == 1 and not said["ok"] and not one["readable"]
    (found,) = one["findings"]
    assert "main.md: cannot read as UTF-8" in found["message"]
    assert _of_g13(project, capsys) == [(found["code"], found["message"])]


def test_a_round_whose_copy_cannot_be_read_still_has_its_copy_and_its_journal(
    project: Path, capsys
) -> None:
    _opened(project, _point("1.1", "Done.", changed=[{"kind": "text", "quote": NEW}]))
    (before,) = _said(project, capsys)[1]["rounds"]
    (project / "revision" / "round-1" / "submitted" / "main.md").write_bytes(b"caf\xe9")
    (after,) = _said(project, capsys)[1]["rounds"]
    assert before["sent"]["kept"] and after["sent"] == before["sent"]
    assert after["journal"] == before["journal"] and not after["readable"]


@pytest.mark.parametrize("spoiled", ["another note", "its own copy"])
def test_a_point_that_was_written_is_told_beside_what_cannot_be_read(
    project: Path, capsys, spoiled: str
) -> None:
    """It was written, and the exit status said that it had been refused."""
    _opened(project, _point("1.1", "Done.", changed=[{"kind": "text", "quote": NEW}]))
    assert main(["respond", str(project), "--open"]) == 0
    if spoiled == "another note":
        _note(project).write_text(NO_YAML, encoding="utf-8", newline="\n")
        number = 2
    else:
        (project / "revision" / "round-1" / "submitted" / "main.md").write_bytes(b"caf\xe9")
        number = 1
    capsys.readouterr()
    given = ["--point", "1.1", "--round", str(number), "--response", "Words.", "--json"]
    assert main(["respond", str(project), *given]) == 0
    printed = capsys.readouterr()
    rounds = {one["round"]: one for one in json.loads(printed.out)["rounds"]}
    assert [rounds[1]["readable"], rounds[2]["readable"]] == [False, True]
    note = project / "revision" / f"round-{number}.yaml"
    assert "Words." in note.read_text(encoding="utf-8")
    # Said of the round that was written, and of no other.
    assert ("main.md: cannot read as UTF-8" in printed.err) == (number == 1)


@pytest.mark.parametrize("spoiled", ["the note", "the copy"])
def test_the_word_letter_of_a_round_that_cannot_be_read_is_told_as_not_made(
    project: Path, capsys, spoiled: str
) -> None:
    _opened(project, _point("1.1", "Done.", changed=[{"kind": "text", "quote": NEW}]))
    if spoiled == "the note":
        _note(project).write_text(NO_YAML, encoding="utf-8", newline="\n")
    else:
        (project / "revision" / "round-1" / "submitted" / "main.md").write_bytes(b"caf\xe9")
    capsys.readouterr()
    assert main(["respond", str(project), "--word", "--json"]) == 2
    said = json.loads(capsys.readouterr().out)
    assert not said["ok"] and not said["rounds"][0]["readable"]
    assert "round-1.yaml cannot be read as a round" in said["letter"]["why"]


def test_a_round_opened_beside_one_that_cannot_be_read_is_told(project: Path, capsys) -> None:
    """A program that was given no object tried again, and opened one more."""
    _opened(project, _point("1.1"))
    _note(project).write_text(NO_YAML, encoding="utf-8", newline="\n")
    capsys.readouterr()
    assert main(["respond", str(project), "--open", "--json"]) == 0
    said = json.loads(capsys.readouterr().out)
    assert [(one["round"], one["readable"]) for one in said["rounds"]] == [(1, False), (2, True)]


def test_a_manuscript_that_cannot_be_read_is_no_fault_of_a_round(project: Path, capsys) -> None:
    """A project that cannot be read has no object, as of every command."""
    _opened(project, _point("1.1", "Done.", changed=[{"kind": "text", "quote": NEW}]))
    (project / "manuscript" / "main.md").write_bytes(b"caf\xe9")
    capsys.readouterr()
    assert main(["respond", str(project), "--json"]) == 2
    printed = capsys.readouterr()
    assert not printed.out and "main.md: cannot read as UTF-8" in printed.err


def test_a_value_that_does_not_exist_fails_while_drafting(project: Path, capsys) -> None:
    """As it does in `check`: G2 holds nothing of a reply back until the submission."""
    _opened(project, _point("1.1", "It is {{results.no.such}}.", rebutted="It was planned."))
    status, said = _said(project, capsys)
    (point,) = _points(said).values()
    assert [(one["code"], one["severity"]) for one in point["findings"]] == [
        ("unresolved-binding", "fail")]  # fmt: skip
    assert status == 1 and not said["ok"] and point["state"] == "refused"


def test_a_copy_that_cannot_be_read_is_a_finding_and_the_rounds_are_told(
    project: Path, capsys
) -> None:
    """Saved again as Latin-1. No claim is about the text, and nothing has to read it."""
    _opened(project, _point("1.1", "No.", rebutted="It was planned."))
    (project / "revision" / "round-1" / "submitted" / "main.md").write_bytes(b"caf\xe9")
    status, said = _said(project, capsys)
    (one,) = said["rounds"]
    assert status == 0 and one["sent"]["kept"]
    assert _codes(one) == ["submitted-copy-altered"]


def test_a_round_that_keeps_no_copy_says_so(project: Path, capsys) -> None:
    """A claim nobody can check does not refuse its point, as it does not block (G13)."""
    _opened(project, _point("1.1", "Added.", changed=[{"kind": "text", "quote": NEW}]))
    document = yaml.safe_load(_note(project).read_text(encoding="utf-8"))
    del document["submitted_copy"], document["submitted_sha256"]
    _note(project).write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")
    (project / "revision" / "round-1" / "submitted" / "main.md").unlink()
    for path in (project / "revision" / "round-1" / "submitted").rglob("*.md"):
        path.unlink()
    _status, said = _said(project, capsys, "--submission")
    (one,) = said["rounds"]
    assert one["sent"]["kept"] is False
    (point,) = _points(said).values()
    assert point["state"] == "answered"
    assert _codes(point["claims"][0]) == ["quoted-text-unchecked"]


@pytest.mark.parametrize("words", ["", "  \n"])
def test_a_blank_response_is_no_answer(project: Path, capsys, words: str) -> None:
    claim = [{"kind": "text", "quote": NEW}]
    _opened(project, _point("1.1", words, changed=claim, rebutted="A reason alone."))
    _status, said = _said(project, capsys)
    (point,) = _points(said).values()
    assert point["state"] == "unanswered"
    # Its claims are given, though none is read before there is an answer.
    assert [claim["quote"] for claim in point["claims"]] == [NEW]
