"""One finding of a reading, or one comment of a co-author, answered in its record, and nothing
else of the file touched (`answering/finding.py`). What counts as an answer is G11's to say
(`test_review.py`, `test_filed_comments.py`); here is what is written, and what is refused
before anything is."""

from __future__ import annotations

import hashlib
import json
import shutil
from datetime import date
from pathlib import Path

import pytest
import yaml
from lsp_client import link_folder

from manuscript_guard.answering.finding import Answer, answer
from manuscript_guard.answering.points import PointRefusedError
from manuscript_guard.cli import main
from manuscript_guard.contracts._schema import ContractError
from manuscript_guard.contracts.project import load_project
from manuscript_guard.text_files import TextChangedError

EXAMPLE = Path(__file__).parents[1] / "example"
TODAY = date(2026, 12, 30)
READING = "review/round-1/reader.yaml"
COMMENTS = "review/comments/manuscript-0123456789ab/ana-author.yaml"
DESIGN = "review/design/round-1/methods.yaml"

#: A reading as a person files and answers one: words of theirs between the findings, one
#: finding answered, one left, and one with the reader's own wording under it.
RECORD = f"""\
# Read on paper, on the train.
schema: manuscript-guard/review/1
round: 1
reviewer: reader
reviewed_by: Bo Sample
reviewed_on: 2026-12-01
manuscript_sha256: {'d' * 64}
verdict: minor-revision
findings:
  # The one that matters.
  - id: r1
    severity: major
    finding: >-
      The interval is not
      given.
    # Ask Ada first.

  - id: r2
    severity: minor
    finding: "Say \\"adults\\" in the title."
    resolution: The title says so.   # Ada, on the phone
    resolved_on: 2026-12-02

  - id: r3
    severity: minor
    finding: |
      Two readings are possible.

      Which one?
    edits:
      - old: may
        new: might
    overridden: The first is meant.
    overridden_by: Ada Example
    resolved_on: 2026-12-02
  # Nothing after this one.
summary: Close.
"""

FILED = f"""\
schema: manuscript-guard/comments/1
commenter: Ana Author
document: manuscript
built_from: {'a' * 64}
filed_on: '2026-12-01'
words_sha256: {'b' * 64}
findings:
- id: c1
  key: durable:1A2B
  severity: comment
  block: paragraph
  anchored: the signal
  finding: This contradicts Table 2.
  replies:
  - by: Bo Sample
    text: It does.
"""

PLAN = f"""\
schema: manuscript-guard/design-review/1
round: 1
reviewer: methods
reviewed_by: Bo Sample
reviewed_on: 2026-12-01
plan_sha256: {'c' * 64}
verdict: minor-revision
findings:
  - id: d1
    severity: major
    finding: No sample size.
"""


@pytest.fixture
def paper(tmp_path: Path) -> Path:
    """A project with one reading, one co-author's comments and one reading of the design."""
    root = tmp_path / "paper"
    for name, text in ((READING, RECORD), (COMMENTS, FILED), (DESIGN, PLAN)):
        (root / name).parent.mkdir(parents=True)
        (root / name).write_bytes(text.encode("utf-8"))
    for name in ("paper.yaml", "authors.yaml"):
        shutil.copyfile(EXAMPLE / name, root / name)
    return root


def give(root: Path, said: Answer, record: str = READING, **options):
    project, _ = load_project(root)
    return answer(project, record, said, today=TODAY, **options)


def text_of(root: Path, record: str = READING) -> str:
    return (root / record).read_bytes().decode("utf-8")


def lines_changed(before: str, after: str) -> tuple[list[str], list[str]]:
    """The lines of `before` that are gone, and those of `after` that are new, each in order."""
    import difflib

    said = list(difflib.ndiff(before.splitlines(), after.splitlines()))
    return ([one[2:] for one in said if one.startswith("- ")],
            [one[2:] for one in said if one.startswith("+ ")])  # fmt: skip


def test_what_was_done_is_written_under_the_finding_and_nothing_else_changes(paper: Path) -> None:
    written = give(paper, Answer("r1", done="The interval is in the second sentence."))
    after = text_of(paper)
    assert lines_changed(RECORD, after) == ([], [
        "    resolution: The interval is in the second sentence.",
        "    resolved_on: 2026-12-30",
    ])  # fmt: skip
    # Under the finding's words, and above the remark that stands after them.
    assert "given.\n    resolution:" in after and "2026-12-30\n    # Ask Ada first." in after
    assert written.changed and written.path == paper / READING and written.instead is None
    assert written.digest == hashlib.sha256((paper / READING).read_bytes()).hexdigest()


def test_why_it_is_left_carries_the_author_as_authors_yaml_writes_the_name(paper: Path) -> None:
    """`--as` takes what `approve` and `sign` take, and the record gets the whole name."""
    for said in ("Example", "ada example", "0000-0002-1825-0097", "ada.example@invalid.example"):
        (paper / READING).write_bytes(RECORD.encode("utf-8"))
        give(paper, Answer("r1", left="It is in the supplement.", by=said))
        assert lines_changed(RECORD, text_of(paper)) == ([], [
            "    resolved_on: 2026-12-30",
            "    overridden: It is in the supplement.",
            "    overridden_by: Ada Example",
        ]), said  # fmt: skip


@pytest.mark.parametrize("said", ["Bo Sample", "claude-opus-5", "", "   ", None])
def test_a_name_that_is_no_author_s_is_refused(paper: Path, said: str | None) -> None:
    with pytest.raises(PointRefusedError, match="author"):
        give(paper, Answer("r1", left="It is in the supplement.", by=said))
    assert text_of(paper) == RECORD


def test_one_answer_takes_the_place_of_the_other(paper: Path) -> None:
    """A finding with both is one nobody can say was settled how."""
    written = give(paper, Answer("r3", done="It says which."))
    gone, new = lines_changed(RECORD, text_of(paper))
    assert gone == ["    overridden: The first is meant.", "    overridden_by: Ada Example",
                    "    resolved_on: 2026-12-02"]  # fmt: skip
    assert new == ["    resolution: It says which.", "    resolved_on: 2026-12-30"]
    assert written.instead == "The first is meant."


def test_a_remark_beside_the_old_answer_is_not_lost_in_silence(paper: Path) -> None:
    """The remark stays on its line where the words are replaced."""
    give(paper, Answer("r2", done="The title and the abstract say so."))
    gone, new = lines_changed(RECORD, text_of(paper))
    assert gone == ["    resolution: The title says so.   # Ada, on the phone",
                    "    resolved_on: 2026-12-02"]  # fmt: skip
    assert new == ["    resolution: The title and the abstract say so.   # Ada, on the phone",
                   "    resolved_on: 2026-12-30"]  # fmt: skip


def test_an_answer_is_taken_back(paper: Path) -> None:
    written = give(paper, Answer("r3"))
    gone, new = lines_changed(RECORD, text_of(paper))
    assert (len(gone), new) == (3, []) and written.instead == "The first is meant."
    with pytest.raises(PointRefusedError, match="r1 has no answer"):
        give(paper, Answer("r1"))


@pytest.mark.parametrize("said", [Answer("r2"), Answer("r2", left="It is meant.", by="Example")],
                         ids=["taken-back", "left-instead"])  # fmt: skip
@pytest.mark.parametrize("answer_as_typed, line", [
    ("    resolution: The title says so.   # Ada, on the phone\n", 21),
    ("    resolution: The title says so.\n      # Ada, on the phone\n", 22),
    ("    resolution: >-  # Ada, on the phone\n      The title says so.\n", 21),
    ("    resolution:\n      # Ada, on the phone\n      The title says so.\n", 22),
], ids=["beside", "under", "before-the-words", "above-the-words"])  # fmt: skip
def test_an_answer_with_a_remark_of_the_authors_is_not_taken_out(
    paper: Path, said: Answer, answer_as_typed: str, line: int
) -> None:
    """The remark went with it and nothing said so (round 1 of #1352). One above the answer, on a
    line of its own, is no part of it."""
    held = "    resolution: The title says so.   # Ada, on the phone\n"
    record = RECORD.replace(held, answer_as_typed)
    (paper / READING).write_bytes(record.encode("utf-8"))
    with pytest.raises(PointRefusedError, match=f"a comment on line {line} of the file"):
        give(paper, said)
    assert text_of(paper) == record
    above = RECORD.replace(held, "    # Ada, on the phone\n    resolution: The title says so.\n")
    (paper / READING).write_bytes(above.encode("utf-8"))
    give(paper, said)
    assert "    # Ada, on the phone\n" in text_of(paper)


def test_the_line_of_a_remark_is_the_one_of_the_file(paper: Path) -> None:
    """Of an answer on three lines the third was looked at once the first two had gone."""
    record = RECORD.replace("overridden_by: Ada Example\n    resolved_on: 2026-12-02\n",
                            "overridden_by: Ada Example\n    resolved_on: 2026-12-02  # late\n")
    assert record.split("\n")[34].endswith("# late")
    (paper / READING).write_bytes(record.replace("\n", "\r\n").encode("utf-8"))
    with pytest.raises(PointRefusedError, match="a comment on line 35 of the file"):
        give(paper, Answer("r3"))


@pytest.mark.parametrize("said", [
    Answer("r2", done="Title changed."), Answer("r2", left="No room.", by="Example"), Answer("r2"),
], ids=["done", "left", "taken-back"])  # fmt: skip
def test_of_two_answers_to_one_finding_neither_goes_in_silence(paper: Path, said: Answer) -> None:
    """The schema allows both, and only the words of the first were given back (round 2 of
    #1352)."""
    held = "    resolved_on: 2026-12-02\n\n  - id: r3"
    record = RECORD.replace("   # Ada, on the phone", "").replace(held, (
        "    overridden: The journal's limit leaves no room.\n"
        f"    overridden_by: Ada Example\n{held}"))  # fmt: skip
    assert record.count("overridden:") == 2
    (paper / READING).write_bytes(record.encode("utf-8"))
    with pytest.raises(PointRefusedError, match="r2 says both what was done and why it is left"):
        give(paper, said)
    assert text_of(paper) == record


@pytest.mark.parametrize("linked", ["the project", "the record's folder"])
@pytest.mark.parametrize("form", [["--json"], []], ids=["as-data", "in-words"])
def test_a_record_named_through_a_link_is_answered_and_said_to_be(
    paper: Path, capsys, linked: str, form: list[str]
) -> None:
    """The answer was written, and the command then ended in exit 2 (round 1 of #1352)."""
    link = paper.parent / "linked"
    if linked == "the project":
        link_folder(link, paper)
        named = link / READING
    else:
        link_folder(link, (paper / READING).parent)
        named = link / Path(READING).name
    said = ["review", str(paper), "--answer", "r1", "--in", str(named), "--done", "Done.", *form]
    assert main(said) == 0
    told = capsys.readouterr()
    assert READING in told.out and not told.err
    assert "    resolution: Done.\n" in text_of(paper)


def test_the_same_answer_given_again_changes_nothing(paper: Path) -> None:
    """Its day stays the one it was given on."""
    for said in (Answer("r2", done="The title says so."),
                 Answer("r3", left="The first is meant.", by="Example")):  # fmt: skip
        written = give(paper, said)
        assert not written.changed and text_of(paper) == RECORD


def test_a_comment_of_a_co_author_and_a_reading_of_the_design_take_the_same(paper: Path) -> None:
    give(paper, Answer("c1", done="Table 2 is right now."), COMMENTS)
    give(paper, Answer("d1", left="The register is all there is.", by="Example"), DESIGN)
    assert lines_changed(FILED, text_of(paper, COMMENTS))[0] == []
    assert yaml.safe_load(text_of(paper, COMMENTS))["findings"][0]["resolution"]
    assert yaml.safe_load(text_of(paper, DESIGN))["findings"][0]["overridden_by"] == "Ada Example"


@pytest.mark.parametrize("words", [
    "Two lines.\nThe second.", "A colon: and a # sign.", "'Quoted' and \"quoted\".", "- a dash",
    "Été, 東京, β = 0.5.", "word " * 60 + "end.", "yes", "2026-12-30", "{{results.a}}",
], ids=lambda words: words[:12])  # fmt: skip
def test_any_words_are_read_back_as_they_were_given(paper: Path, words: str) -> None:
    for name in ("r1", "r2", "r3"):
        give(paper, Answer(name, done=words))
        found = {one["id"]: one for one in yaml.safe_load(text_of(paper))["findings"]}
        assert found[name]["resolution"] == words and "overridden" not in found[name]
    # What the readers wrote, and what the author typed beside it, stands.
    after = text_of(paper)
    for line in RECORD.splitlines():
        if not any(key in line for key in ("resol", "overrid")):
            assert line in after.splitlines(), line


def test_line_ends_and_a_last_line_without_one_are_kept(paper: Path) -> None:
    typed = RECORD.replace("\n", "\r\n").encode("utf-8")
    (paper / READING).write_bytes(typed)
    give(paper, Answer("r1", done="Two lines.\nThe second."))
    held = (paper / READING).read_bytes()
    assert held.count(b"\n") == held.count(b"\r\n") > typed.count(b"\r\n")
    (paper / DESIGN).write_bytes(PLAN.rstrip("\n").encode("utf-8"))
    give(paper, Answer("d1", done="It has one."), DESIGN)
    assert yaml.safe_load(text_of(paper, DESIGN))["findings"][0]["finding"] == "No sample size."


def test_a_record_saved_since_it_was_shown_is_left(paper: Path) -> None:
    shown = hashlib.sha256((paper / READING).read_bytes()).hexdigest()
    saved = RECORD.replace("Close.", "Close, but for the interval.")
    (paper / READING).write_bytes(saved.encode("utf-8"))
    with pytest.raises(TextChangedError, match="has changed since it was read"):
        give(paper, Answer("r1", done="Done."), digest=shown)
    assert text_of(paper) == saved
    now = hashlib.sha256(saved.encode("utf-8")).hexdigest()
    assert give(paper, Answer("r1", done="Done."), digest=now.upper()).changed


def test_a_wording_taken_in_word_keeps_its_answer(paper: Path) -> None:
    """The statement on how AI was used counts a wording of a model's that was taken by the
    answer `import` writes of it: replaced, the paper would no longer say so."""
    taken = "'Edited in Word as openai/x suggested: \"may\" now reads \"might\".'"
    text = RECORD.replace("The title says so.", taken)
    (paper / READING).write_bytes(text.encode("utf-8"))
    for said in (Answer("r2", done="Done."), Answer("r2", left="No.", by="Example"), Answer("r2")):
        with pytest.raises(PointRefusedError, match="how AI was used"):
            give(paper, said)
    assert text_of(paper) == text


@pytest.mark.parametrize("record, said, why", [
    (READING, Answer("r9", done="Done."), "no finding r9"),
    (READING, Answer("r1", done="  "), "what was done"),
    (READING, Answer("r1", left=" ", by="Example"), "why it is left"),
    ("review/round-1/none.yaml", Answer("r1", done="Done."), "is no file"),
    ("paper.yaml", Answer("r1", done="Done."), "is no record of a reading"),
    ("review/panel-1.yaml", Answer("r1", done="Done."), "is no record of a reading"),
    ("../elsewhere.yaml", Answer("r1", done="Done."), "is no record of a reading"),
], ids=["no-finding", "no-words", "no-reason", "no-file", "outside-review", "a-panel",
        "outside-the-project"])  # fmt: skip
def test_what_cannot_be_answered_is_refused(paper: Path, record: str, said: Answer,
                                            why: str) -> None:  # fmt: skip
    (paper / "review/panel-1.yaml").write_text(
        "schema: manuscript-guard/panel/1\nround: 1\nreviewers: []\n", encoding="utf-8")
    (paper.parent / "elsewhere.yaml").write_text(RECORD, encoding="utf-8")
    with pytest.raises(ContractError, match=why):
        give(paper, said, record)
    assert text_of(paper) == RECORD
    assert (paper.parent / "elsewhere.yaml").read_text(encoding="utf-8") == RECORD


def test_a_record_on_another_computer_is_not_looked_for(paper: Path, monkeypatch) -> None:
    """To ask whether it is there would send that computer who is asking."""
    looked: list[str] = []
    for name in ("resolve", "is_file"):
        was = getattr(Path, name)
        monkeypatch.setattr(Path, name, lambda self, *rest, was=was, **more: (
            looked.append(str(self)), was(self, *rest, **more))[1])  # fmt: skip
    for record in ("//nas-7/papers/review/round-1/reader.yaml",
                   "\\\\nas-7\\papers\\review\\round-1\\reader.yaml"):  # fmt: skip
        with pytest.raises(PointRefusedError, match="on another computer"):
            give(paper, Answer("r1", done="Done."), record)
    assert looked and not any("nas-7" in one for one in looked)


@pytest.mark.parametrize("old, new, why", [
    ("  - id: r1\n", "  - id: r2\n", "more than one finding r2"),
    ("    severity: minor\n    finding: \"Say", "    severity: awful\n    finding: \"Say",
     "does not have the form"),
    ("round: 1\n", "round: 1\nround: 1\n", "written twice"),
    ("verdict: minor-revision", "verdict: &v minor-revision", "an anchor or an alias"),
    ("resolution: The title says so.   # Ada, on the phone\n",
     "resolution: >-  # Ada, on the phone\n      The title says so.\n", "a comment on line"),
    ("round: 1\n", "round: [1\n", "cannot be read as YAML"),
], ids=["same-id", "no-form", "key-twice", "anchor", "a-remark-would-go", "not-yaml"])  # fmt: skip
def test_a_record_that_cannot_be_changed_safely_is_left(paper: Path, old: str, new: str,
                                                        why: str) -> None:  # fmt: skip
    text = RECORD.replace(old, new, 1)
    assert text != RECORD
    (paper / READING).write_bytes(text.encode("utf-8"))
    with pytest.raises(ContractError, match=why):
        give(paper, Answer("r2", done="Done."))
    assert text_of(paper) == text


def test_a_finding_between_braces_is_said_to_be(paper: Path) -> None:
    (paper / DESIGN).write_bytes(PLAN.split("  - id: d1")[0].encode("utf-8")
                                 + b"  - {id: d1, severity: major, finding: No size.}\n")
    with pytest.raises(PointRefusedError, match="between braces"):
        give(paper, Answer("d1", done="Done."), DESIGN)


def test_the_words_of_a_reader_go_into_no_refusal(paper: Path) -> None:
    """What `serve` sends as an error may be kept in a program's log."""
    text = RECORD.replace("severity: minor", "severity: the secret words", 1)
    (paper / READING).write_bytes(text.encode("utf-8"))
    with pytest.raises(ContractError) as refused:
        give(paper, Answer("r1", done="Done."))
    assert "secret" not in str(refused.value)


def test_of_two_findings_with_one_id_the_place_says_which(paper: Path) -> None:
    """A reader may number two findings alike, and G11 holds each by its place."""
    twice = RECORD.replace("  - id: r2\n", "  - id: r1\n")
    (paper / READING).write_bytes(twice.encode("utf-8"))
    for said, why in ((Answer("r1", done="Done."), "more than one finding r1, at places 1, 2: "),
                      (Answer("r1", done="Done.", place=3), "place 3 of the record, but at 1, 2"),
                      (Answer("r3", done="Done.", place=1), "place 1 of the record, but at 3"),
                      ):  # fmt: skip
        with pytest.raises(PointRefusedError, match=why):
            give(paper, said)
    assert text_of(paper) == twice
    assert give(paper, Answer("r1", done="Done.", place=1)).place == 1
    first, second, _third = yaml.safe_load(text_of(paper))["findings"]
    assert (first["resolution"], second["resolution"]) == ("Done.", "The title says so.")
    assert give(paper, Answer("r3", done="Done.")).place == 3


# ---------------------------------------------------------------- `review --answer`


def test_the_command_says_what_it_wrote_and_what_was_there(paper: Path, capsys) -> None:
    said = ["review", str(paper), "--answer", "r3", "--in", READING]
    left = ["--leave", "The first,\nas the Methods say.", "--as", "Example"]
    assert main([*said, *left]) == 0
    assert capsys.readouterr().out == (
        f'wrote the answer to r3 in {READING}, in place of: "The first is meant."\n')
    assert main([*said, *left]) == 0
    assert capsys.readouterr().out == f"{READING} has this answer to r3 already\n"
    assert main([*said, "--take-back"]) == 0
    assert capsys.readouterr().out == (
        f'took the answer to r3 out of {READING}: "The first, as the Methods say."\n')
    assert main([*said, "--done", "It says which."]) == 0
    assert capsys.readouterr().out == f"wrote the answer to r3 in {READING}\n"


def test_a_program_is_told_the_answer_and_the_digest_for_the_next(paper: Path, capsys) -> None:
    def told(finding: str, *options: str) -> dict:
        assert main(["review", str(paper), "--answer", finding, "--in", READING, "--json",
                     *options]) == 0  # fmt: skip
        return json.loads(capsys.readouterr().out)

    today = date.today().isoformat()
    first = told("r3", "--done", "It says which.")
    assert first == {
        "schema": "manuscript-guard/review-answer/1", "file": READING, "id": "r3", "place": 3,
        "digest": hashlib.sha256((paper / READING).read_bytes()).hexdigest(), "changed": True,
        "answer": {"resolution": "It says which.", "resolved_on": today, "overridden": None,
                   "overridden_by": None},
        "instead": "The first is meant.",
    }  # fmt: skip
    second = told("r3", "--take-back", "--record-digest", first["digest"])
    assert (second["answer"], second["instead"]) == (None, "It says which.")
    left = ("--leave", "It is in the supplement.", "--as", "Example", "--place", "1")
    third = told("r1", *left, "--record-digest", second["digest"])
    assert third["answer"] == {"resolution": None, "resolved_on": today,
                               "overridden": "It is in the supplement.",
                               "overridden_by": "Ada Example"}  # fmt: skip
    assert told("r1", *left) == {**third, "changed": False, "instead": None}


def test_an_answer_there_already_keeps_its_day(paper: Path, capsys) -> None:
    assert main(["review", str(paper), "--answer", "r2", "--in", READING, "--json", "--done",
                 "The title says so."]) == 0  # fmt: skip
    assert json.loads(capsys.readouterr().out)["answer"]["resolved_on"] == "2026-12-02"


@pytest.mark.parametrize("options, why", [
    (["--done", "x"], "--done goes with --answer"),
    (["--json", "--record-digest", "0"], "--record-digest goes with --answer"),
    (["--place", "1"], "--place goes with --answer"),
    (["--answer", "r1", "--done", "x"], "--in names the record"),
    (["--answer", "r1", "--in", READING], "takes one of these"),
    (["--answer", "r1", "--in", READING, "--done", "x", "--take-back"], "takes one of these"),
    (["--answer", "r1", "--in", READING, "--leave", "x"], "--as which author"),
    (["--answer", "r1", "--in", READING, "--done", "x", "--as", "Example"], "goes with --leave"),
    (["--answer", "r1", "--in", READING, "--done", "x", "--seal", "reader"], "not with --seal"),
    (["--answer", "r1", "--in", READING, "--done", "x", "--round", "1"], "not with --round"),
    (["--answer", "r1", "--in", READING, "--done", "x", "--ai-use"], "not with --ai-use"),
    (["--answer", "r1", "--in", READING, "--done", "x", "--submission"], "not with --submission"),
    (["--answer", "r9", "--in", READING, "--done", "x"], "no finding r9"),
    (["--answer", "r1", "--in", READING, "--leave", "x", "--as", "Bo"], "not an author"),
    (["--answer", "r1", "--in", READING, "--done", "x", "--record-digest", "0" * 64], "changed"),
], ids=lambda one: one if isinstance(one, str) else "")  # fmt: skip
def test_what_does_not_go_together_is_refused_with_nothing_written(
    paper: Path, capsys, options: list[str], why: str
) -> None:
    assert main(["review", str(paper), *options]) == 2
    told = capsys.readouterr()
    assert why in told.err and not told.out
    assert text_of(paper) == RECORD


def test_g11_and_the_rounds_as_data_count_the_answer(project: Path, capsys) -> None:
    """The example's own first round: what a program was shown is what it answers, and the
    reader's words stay sealed."""
    from manuscript_guard.gates.review import reading_digest

    def raised() -> tuple[dict, dict]:
        main(["review", str(project), "--json"])
        said = json.loads(capsys.readouterr().out)
        return next((reading, one) for by in said["rounds"][0]["reviewers"]
                    for reading in by["readings"] for one in reading["raised"]
                    if one["severity"] == "major")  # fmt: skip

    reading, finding = raised()
    record = project / reading["file"]
    seal = reading_digest(yaml.safe_load(record.read_text(encoding="utf-8")))
    said = ["review", str(project), "--answer", finding["id"], "--in", reading["file"], "--json"]
    assert main([*said, "--take-back", "--record-digest", reading["digest"]]) == 0
    capsys.readouterr()
    reading, finding = raised()
    assert not finding["answered"] and finding["findings"]
    assert main([*said, "--leave", "It is named in the Methods.", "--as", "Example",
                 "--record-digest", reading["digest"]]) == 0  # fmt: skip
    told = json.loads(capsys.readouterr().out)
    reading, finding = raised()
    assert finding["answer"] == told["answer"] and not finding["findings"]
    assert reading["digest"] == told["digest"]
    assert reading_digest(yaml.safe_load(record.read_text(encoding="utf-8"))) == seal
