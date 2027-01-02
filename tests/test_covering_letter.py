"""The covering letter (`covering_letter.py`): a text of the project, one for each journal, begun
with what is on record and with marked gaps for what only the authors can say; read by `check`,
which a gap or a number typed by hand fails at submission; and packed by `submit` as a Word file."""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import build_runs
import pytest
import yaml
from build_runs import main_text
from held_json import held
from test_build import docx_text

from manuscript_guard import covering_letter
from manuscript_guard.cli import main
from manuscript_guard.contracts import load_project

pandoc = pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")

LETTER = "covering-letters/demo-journal.md"
JOURNAL = "Journal of Demonstrative Pharmacoepidemiology"
REPORTS = "It reports a signal, with an odds ratio of {{results.ror.point}}."
Said = tuple[int, dict[str, Any], str]


def _set(root: Path, **values: Any) -> None:
    path = root / "paper.yaml"
    paper = yaml.safe_load(path.read_text(encoding="utf-8"))
    paper.update(values)
    path.write_text(yaml.safe_dump(paper, sort_keys=False, allow_unicode=True), encoding="utf-8")


def _begin(root: Path) -> Path:
    assert main(["covering-letter", str(root), "--begin"]) == 0
    return root / LETTER


def _finished(root: Path, says: str = REPORTS) -> Path:
    """The letter begun, its first gap answered with `says` and each of the others in words."""
    path = _begin(root)
    path.write_text(_finished_text(path.read_text(encoding="utf-8"), says), encoding="utf-8")
    return path


def _finished_text(text: str, says: str = "Its readers weigh such signals.") -> str:
    while "[TO BE WRITTEN" in text:
        start = text.index("[TO BE WRITTEN")
        text = text[:start] + says + text[text.index("]", start) + 1 :]
        says = "Its readers weigh such signals."
    return text


def _of_the_letter(root: Path, stage: str = "submission") -> dict[str, str]:
    """What `check` finds in the covering letters at a stage: each code with its severity."""
    from manuscript_guard.running import run_all

    report = run_all(root, stage=stage)[0]
    return {one.code: one.severity for one in report.findings
            if one.path is not None and one.path.parent.name == "covering-letters"}  # fmt: skip


def test_a_number_beside_the_word_for_a_telephone_is_told_how_one_is_written(project: Path) -> None:
    """No rule knows every telephone number, so what to do of one is in the finding."""
    from manuscript_guard.running import run_all

    _finished(project, "I am reached by telephone: 912 345 678.\n\nWe followed 312 patients.")
    hints = [one.hint for one in run_all(project, stage="submission")[0].findings
             if one.code == "letter-unbound-number"]  # fmt: skip
    assert ['from "+"' in hint for hint in hints] == [True, True, True, False]
    assert all("`submit` fills it in" in hint for hint in hints)


@pytest.fixture
def said(project: Path, capsys: pytest.CaptureFixture[str]) -> Callable[..., Said]:
    """A command run on the project with `--json`: its exit, its object, what it said beside."""

    def run(command: str, *options: str) -> Said:
        capsys.readouterr()
        code = main([command, str(project), *options, "--json"])
        out, err = capsys.readouterr()
        return code, held(command, out), err

    return run


# ------------------------------------------------------------------------------- begun


def test_a_letter_is_begun_with_what_is_on_record_and_a_gap_for_the_rest(project: Path) -> None:
    text = _begin(project).read_text(encoding="utf-8")
    paper = load_project(project)[0]
    (author,) = [one for one in paper.authors["authors"] if one.get("corresponding")]
    for fact in (paper.paper["title"], JOURNAL, author["family"], author["email"]):
        assert fact in text, fact
    assert text.count("[TO BE WRITTEN: ") == 2
    assert "under consideration at no other journal" in text and "approved" in text
    # It drafts nothing of what the paper says.
    abstract = main_text(project).read_text(encoding="utf-8").split("# Abstract")[1][:2000]
    sentences = [one.strip() for one in abstract.replace("\n", " ").split(". ") if len(one) > 40]
    assert sentences and not [one for one in sentences if one in text]


def test_a_letter_that_is_there_is_never_written_over(project: Path) -> None:
    path = _begin(project)
    path.write_text("Dear Editor,\n", encoding="utf-8")
    assert main(["covering-letter", str(project), "--begin"]) == 2
    assert path.read_text(encoding="utf-8") == "Dear Editor,\n"


def test_each_journal_has_its_own_letter_and_the_one_sent_stays(project: Path) -> None:
    first = _finished(project)
    sent = first.read_bytes()
    profiles = project / "profiles" / "journals"
    other = (profiles / "demo-journal.yaml").read_text(encoding="utf-8")
    name = yaml.safe_load(other)["name"]
    (profiles / "other.yaml").write_text(other.replace(name, "The Other Journal"), encoding="utf-8")
    _set(project, target_journal="other")
    assert _of_the_letter(project) == {}, "the letter to the first journal is no longer read"
    assert main(["covering-letter", str(project), "--begin"]) == 0
    second = (project / "covering-letters" / "other.md").read_text(encoding="utf-8")
    assert "The Other Journal" in second and name not in second
    assert first.read_bytes() == sent


@pytest.mark.parametrize(("journal", "file"), [("demo-journal", "demo-journal-round-1.md"),
                                               ("another", "demo-journal.md")])  # fmt: skip
def test_a_revision_for_the_journal_has_a_letter_of_its_own(
    project: Path, journal: str, file: str
) -> None:
    """The one that went with the first submission is what the editor has."""
    assert main(["respond", str(project), "--open"]) == 0
    note = project / "revision" / "round-1.yaml"
    round_ = yaml.safe_load(note.read_text(encoding="utf-8"))
    note.write_text(yaml.safe_dump({**round_, "journal": journal}), encoding="utf-8")
    assert main(["covering-letter", str(project), "--begin"]) == 0
    (made,) = (project / "covering-letters").iterdir()
    assert made.name == file
    assert ("revised" in made.read_text(encoding="utf-8")) == ("round" in file)


def test_an_earlier_paper_that_overlaps_is_named_in_the_letter(project: Path) -> None:
    _related(project)
    text = _begin(project).read_text(encoding="utf-8")
    assert "An earlier look at hepatic injury" in text and "preprint" in text
    assert "letter-overlap-undeclared" not in _of_the_letter(project)


def _related(root: Path) -> None:
    """An earlier preprint of the same data, which the paper's Methods are taken to disclose."""
    (root / "literature" / "related.yaml").write_text(yaml.safe_dump({
        "schema": "manuscript-guard/related/1",
        "outputs": [{"id": "earlier", "kind": "preprint", "shares": ["data", "authors"],
                     "title": "An earlier look at hepatic injury",
                     "disclosed_by": "We analysed a synthetic spontaneous reporting database",
                     "files_unavailable": "not kept"}],
    }), encoding="utf-8")  # fmt: skip


@pytest.mark.parametrize("journal", [None, "../outside", "nested/name", ".hidden"])
def test_no_letter_is_begun_for_no_journal_or_one_that_names_no_file(
    project: Path, journal: str | None
) -> None:
    _set(project, target_journal=journal) if journal else _without_a_journal(project)
    before = {path for path in project.parent.rglob("*") if path.is_file()}
    assert main(["covering-letter", str(project), "--begin"]) == 2
    assert {path for path in project.parent.rglob("*") if path.is_file()} == before


def _without_a_journal(root: Path) -> None:
    path = root / "paper.yaml"
    paper = yaml.safe_load(path.read_text(encoding="utf-8"))
    del paper["target_journal"]
    path.write_text(yaml.safe_dump(paper, sort_keys=False), encoding="utf-8")


def test_a_journal_with_no_profile_leaves_a_gap_for_its_name(project: Path) -> None:
    _set(project, target_journal="unread")
    assert main(["covering-letter", str(project), "--begin"]) == 0
    text = (project / "covering-letters" / "unread.md").read_text(encoding="utf-8")
    assert "the editor of [TO BE WRITTEN: the journal's name" in text


# ------------------------------------------------------------------------------- read


def test_a_gap_is_a_note_while_the_paper_is_written_and_fails_at_submission(project: Path) -> None:
    _begin(project)
    assert _of_the_letter(project, "drafting") == {"letter-gap": "info"}
    assert _of_the_letter(project) == {"letter-gap": "fail"}


def test_a_finished_letter_has_nothing_found_in_it(project: Path) -> None:
    path = _finished(project)
    path.write_text("31 December 2026\n\nManuscript number: JDEMO-D-26-00412R1\n\n"
                    + path.read_text(encoding="utf-8"), encoding="utf-8")  # fmt: skip
    assert _of_the_letter(project) == {}


@pytest.mark.parametrize("typed", ["It reports 4,218 patients.", "The odds ratio was 2.31.",
                                   "It has 3 figures.", "31 of them died in May."])  # fmt: skip
def test_a_number_typed_in_the_letter_fails_at_submission(project: Path, typed: str) -> None:
    _finished(project, typed)
    assert _of_the_letter(project) == {"letter-unbound-number": "fail"}
    assert _of_the_letter(project, "drafting") == {"letter-unbound-number": "info"}


def test_a_number_of_the_record_is_no_number_typed(project: Path) -> None:
    """The author's address, and the title as `paper.yaml` has it."""
    path = project / "authors.yaml"
    authors = yaml.safe_load(path.read_text(encoding="utf-8"))
    for place in authors["affiliations"]:
        place["text"] += ", 14000 Caen, France"
    path.write_text(yaml.safe_dump(authors, allow_unicode=True), encoding="utf-8")
    _set(project, title="A cohort of 1998 with example-drug")
    letter = _finished(project)
    assert "14000" in letter.read_text(encoding="utf-8")
    assert _of_the_letter(project) == {}
    letter.write_text(letter.read_text(encoding="utf-8") + "\nWe followed 14000 of them.\n",
                      encoding="utf-8")  # fmt: skip
    assert _of_the_letter(project) == {"letter-unbound-number": "fail"}


@pytest.mark.parametrize("bound", ["{{results.no_such_key}}", "{{table.no_such_table}}",
                                   "{{figure.forest}}"])  # fmt: skip
def test_a_binding_that_prints_nothing_in_a_letter_fails(project: Path, bound: str) -> None:
    _finished(project, f"It reports {bound} of them.")
    assert _of_the_letter(project) == {"unresolved-binding": "fail"}


def test_what_a_model_leaves_in_a_letter_fails_as_in_the_paper(project: Path) -> None:
    _finished(project, "As of my last training, nobody had reported it.")
    assert _of_the_letter(project).get("model-artefact") == "fail"


@pytest.mark.parametrize("says", ["", " \n\n", "<!-- to write -->\n"])
def test_a_letter_with_no_words_fails_at_submission(project: Path, says: str) -> None:
    _begin(project).write_text(says, encoding="utf-8")
    assert _of_the_letter(project) == {"letter-empty": "fail"}


def test_a_letter_that_is_not_text_is_said_and_stops_no_gate(project: Path) -> None:
    _begin(project).write_bytes(b"\xff\xfe\x00Dear")
    assert _of_the_letter(project) == {"letter-unreadable": "fail"}


def test_a_letter_whose_facts_have_changed_is_a_warning(project: Path) -> None:
    path = _finished(project)
    _set(project, title="Another title altogether")
    assert _of_the_letter(project) == {"letter-title-differs": "warn"}
    text = path.read_text(encoding="utf-8").replace(JOURNAL, "The Lancet")
    path.write_text(text, encoding="utf-8")
    assert _of_the_letter(project)["letter-journal-unnamed"] == "warn"
    _related(project)
    assert _of_the_letter(project)["letter-overlap-undeclared"] == "warn"


def _titled(root: Path, title: str) -> None:
    path = root / "literature" / "related.yaml"
    related = yaml.safe_load(path.read_text(encoding="utf-8"))
    related["outputs"][0]["title"] = title
    path.write_text(yaml.safe_dump(related, allow_unicode=True), encoding="utf-8")


@pytest.mark.parametrize("part", [False, True])
def test_this_papers_title_does_not_name_an_earlier_paper_of_the_same(
    project: Path, part: bool
) -> None:
    """The letter always gives the paper's own title, and its preprint has the same one, or one
    that is part of it (round 1 of #1365)."""
    ours = "A cohort of one register with example-drug"
    _set(project, title=ours)
    path = _finished(project)
    _related(project)
    _titled(project, "A cohort of one register" if part else ours)
    begun = path.read_text(encoding="utf-8")
    undeclared = {"letter-overlap-undeclared": "warn"}
    assert _of_the_letter(project) == undeclared
    title = "A cohort of one register" if part else ours
    for says, left in (
        (f"We are glad to send you “{ours}” at last.", undeclared),
        (f"The paper overlaps with earlier work:\n\n- a preprint: “{title}”", {}),
        (f"“{title}” was posted as a preprint in May.", {}),
        (f"“{title}” was posted as a pre-print in May.", {}),
        (f"It is on medRxiv, as “{title}”.", {}),
    ):
        path.write_text(f"{begun}\n{says}\n", encoding="utf-8")
        assert _of_the_letter(project) == left, says


def test_an_abstract_of_the_same_title_is_named_with_where_it_was_given(project: Path) -> None:
    """What the letter is begun with, completed by the author."""
    ours = "A cohort of one register"
    _set(project, title=ours)
    path = _finished(project)
    _related(project)
    related = project / "literature" / "related.yaml"
    related.write_text(related.read_text(encoding="utf-8").replace("preprint", "abstract"),
                       encoding="utf-8")  # fmt: skip
    _titled(project, ours)
    begun = path.read_text(encoding="utf-8")
    for says, left in (
        (f"- an abstract, given at the annual meeting: “{ours}”", {}),
        (f"This work was presented as an abstract at the annual meeting: “{ours}”", {}),
        (f"The abstract of “{ours}” is short.", {"letter-overlap-undeclared": "warn"}),
        # The paper's own abstract (round 5 of #1365).
        (f"We send a manuscript with an abstract and three tables: “{ours}”",
         {"letter-overlap-undeclared": "warn"}),
        (f"It was given before, as an abstract and a poster: “{ours}”", {}),
        (f"The paper overlaps with an abstract: “{ours}”", {}),
        (f"It overlaps with an abstract in Circulation: “{ours}”", {}),
        (f"It overlaps with an abstract published in May:\n\n1. “{ours}”", {}),
        (f"This work overlaps with a conference paper and an abstract of May: “{ours}”", {}),
        (f"This paper has an abstract published in May: “{ours}”", {}),
        (f"We submit a paper with an abstract published in May: “{ours}”", {}),
        (f"We share the title of this paper with an abstract of the congress: “{ours}”", {}),
        (f"We enclose the manuscript, an abstract and three figures:\n\n1. “{ours}”",
         {"letter-overlap-undeclared": "warn"}),
        (f"We enclose an abstract and two figures, as given in your guidelines:\n\n1. “{ours}”",
         {"letter-overlap-undeclared": "warn"}),
    ):
        path.write_text(f"{begun}\n{says}\n", encoding="utf-8")
        assert _of_the_letter(project) == left, says


@pytest.mark.parametrize("says", ["\n1. “{}”", "- “{}”", "\n* “{}”", "“{}”"])
def test_a_preprint_whose_title_is_a_point_of_a_list_is_named(project: Path, says: str) -> None:
    """What it is stands before the list, and the point holds the title alone (round 5 of #1365)."""
    ours = "A cohort of one register"
    _set(project, title=ours)
    path = _finished(project)
    _related(project)
    _titled(project, ours)
    begun = path.read_text(encoding="utf-8")
    assert _of_the_letter(project) == {"letter-overlap-undeclared": "warn"}
    path.write_text(f"{begun}\nIt overlaps with a preprint:\n{says.format(ours)}\n",
                    encoding="utf-8")  # fmt: skip
    assert _of_the_letter(project) == {}


def test_an_article_of_the_same_title_is_named_as_an_earlier_one_and_not_as_the_paper(
    project: Path,
) -> None:
    """A letter calls the paper itself an article (round 3 of #1365)."""
    ours = "A cohort of one register"
    _set(project, title=ours)
    path = _finished(project)
    _related(project)
    related = project / "literature" / "related.yaml"
    related.write_text(related.read_text(encoding="utf-8").replace("preprint", "article"),
                       encoding="utf-8")  # fmt: skip
    _titled(project, ours)
    begun = path.read_text(encoding="utf-8")
    undeclared = {"letter-overlap-undeclared": "warn"}
    for says, left in (
        (f"We submit an article for publication in your journal: “{ours}”", undeclared),
        (f"We submit an article: “{ours}”", undeclared),
        (f"As an article of general interest, we submit: “{ours}”", undeclared),
        (f"It overlaps with an article published in May: “{ours}”", undeclared),
        (f"We submit an article.\n\nIts title is this: “{ours}”", undeclared),
        (f"The paper overlaps with earlier work:\n\n- an article: “{ours}”", {}),
        (f"Earlier work:\n\n- an article, published in a journal in May: “{ours}”", {}),
        (f"Earlier work:\n\n1. an article: “{ours}”\n2) a letter", {}),
    ):
        path.write_text(f"{begun}\n{says}\n", encoding="utf-8")
        assert _of_the_letter(project) == left, says


def test_a_title_that_holds_this_papers_own_names_the_earlier_paper(project: Path) -> None:
    ours = "A cohort of one register"
    _set(project, title=ours)
    path = _finished(project)
    _related(project)
    _titled(project, f"{ours}: an interim look")
    path.write_text(f"{path.read_text(encoding='utf-8')}\nIt follows “{ours}: an interim look”.\n",
                    encoding="utf-8")  # fmt: skip
    assert _of_the_letter(project) == {}


_AN_ANSWER = "It reports one register of reports, read once, with no number given here. " * 5


@pytest.mark.parametrize("answer", [
    lambda gap: gap[:-1] + " " + _AN_ANSWER + "]",
    lambda gap: gap[:-1] + "\n\n" + _AN_ANSWER + "]",
    lambda gap: gap[1:-1] + ". " + _AN_ANSWER,
    lambda gap: gap.replace("TO BE WRITTEN", "TO BE\nWRITTEN"),
], ids=["inside it", "in a paragraph of its own", "without its brackets", "wrapped"])  # fmt: skip
def test_a_gap_answered_where_it_stands_is_still_a_gap(
    project: Path, answer: Callable[[str], str]
) -> None:
    """The words the gap begins with would reach the editor with the answer (round 1 of #1365)."""
    from manuscript_guard.build import covering

    path = _begin(project)
    text = path.read_text(encoding="utf-8")
    gap = text[text.index("[TO BE WRITTEN") : text.index("]") + 1]
    text = _finished_text(text.replace(gap, "HERE", 1)).replace("HERE", answer(gap))
    path.write_text(text, encoding="utf-8")
    assert _of_the_letter(project) == {"letter-gap": "fail"}
    assert covering_letter.gap_in(covering.text(load_project(project)[0]))


def test_words_in_capitals_are_no_gap(project: Path) -> None:
    _finished(project, "We called it LETTERS TO BE WRITTEN BY HAND, after its form.")
    assert _of_the_letter(project) == {}


def test_what_the_journal_calls_the_manuscript_is_its_name_wherever_it_stands(
    project: Path,
) -> None:
    _finished(project, "Thank you for considering manuscript JCE-D-26-00412. We send "
                       "JCE-D-26-00412 again.")  # fmt: skip
    assert _of_the_letter(project) == {}


def test_what_a_remark_says_is_not_said_to_the_editor(project: Path) -> None:
    """The authors' remarks to one another are left out of what is sent, so a title, a journal or
    an earlier paper named in one alone is named nowhere."""
    _finished(project)
    _related(project)
    path = project / LETTER
    path.write_text(f"Dear Editor,\n\n<!-- {path.read_text(encoding='utf-8')}\n"
                    "An earlier look at hepatic injury -->\n\nPlease find our paper.\n",
                    encoding="utf-8")  # fmt: skip
    assert _of_the_letter(project) == dict.fromkeys(
        ("letter-title-differs", "letter-journal-unnamed", "letter-overlap-undeclared"), "warn")


def test_the_letter_is_not_counted_in_the_paper(project: Path) -> None:
    from manuscript_guard.running import run_all

    before = run_all(project, stage="submission")[0].counts
    path = _finished(project)
    path.write_text(path.read_text(encoding="utf-8") + "\nWords upon words.\n" * 3000,
                    encoding="utf-8")  # fmt: skip
    after = run_all(project, stage="submission")[0]
    assert after.counts == before
    assert _of_the_letter(project) == {}


def test_the_note_after_an_edit_names_a_number_typed_in_the_letter(project: Path) -> None:
    from manuscript_guard.hooks_write import _note_on

    path = _finished(project)
    assert _note_on(path) is None
    path.write_text(path.read_text(encoding="utf-8") + "\nWe saw 4,218 of them.\n",
                    encoding="utf-8")  # fmt: skip
    assert "'4,218'" in (_note_on(path) or "")


# ----------------------------------------------------------------------------- the command


def test_the_command_says_where_the_letter_stands(said: Callable[..., Said], project: Path) -> None:
    code, told, err = said("covering-letter")
    assert code == 1 and not told["ok"] and not told["letter"]["exists"]
    assert "--begin" in err and told["error"]["code"] == "none"
    code, told, _err = said("covering-letter", "--begin")
    assert code == 0 and told["letter"]["begun"] and told["letter"]["file"] == LETTER
    assert (told["letter"]["journal"], told["letter"]["name"]) == ("demo-journal", JOURNAL)
    assert [one["code"] for one in told["findings"]] == ["letter-gap", "letter-gap"]
    code, told, _err = said("covering-letter")
    assert code == 1 and told["error"] is None and not told["letter"]["begun"]
    shutil.rmtree(project / "covering-letters")
    _finished(project)
    code, told, _err = said("covering-letter")
    assert code == 0 and told["ok"] and told["findings"] == []
    code, told, _err = said("covering-letter", "--begin")
    assert code == 2 and told["error"]["code"] == "there"


def test_a_letter_begun_beside_results_that_cannot_be_read_is_told(
    said: Callable[..., Said], project: Path
) -> None:
    """It was written, and a program was given no object: it could not know that it is there."""
    (project / "results" / "01_disproportionality.json").write_text("{ no", encoding="utf-8")
    code, told, err = said("covering-letter", "--begin")
    assert (project / LETTER).is_file() and f"wrote {LETTER}" in err
    assert code == 0 and told["ok"] and told["error"] is None and told["letter"]["begun"]
    # And that nothing was found in it is not to be taken for a letter with no gap.
    assert told["findings"] == [] and "01_disproportionality.json" in told["unread"]
    assert told["unread"] in err
    # Asked alone it is a project that cannot be read, which has no object.
    assert main(["covering-letter", str(project), "--json"]) == 2


def test_a_letter_that_was_read_says_nothing_of_it(said: Callable[..., Said]) -> None:
    for options in ((), ("--begin",), ("--begin",), ()):
        assert said("covering-letter", *options)[1]["unread"] is None


def test_what_the_journal_asks_of_the_letter_is_said(
    said: Callable[..., Said], project: Path
) -> None:
    path = project / "profiles" / "journals" / "demo-journal.yaml"
    profile = yaml.safe_load(path.read_text(encoding="utf-8"))
    profile["manual"] = [
        {"rule": "Name three reviewers in the cover letter.", "quote": "Suggest reviewers."},
        {"rule": "Give a running title.", "quote": "A running title."}]  # fmt: skip
    path.write_text(yaml.safe_dump(profile, allow_unicode=True), encoding="utf-8")
    _code, told, err = said("covering-letter", "--begin")
    assert told["asks"] == [{"rule": "Name three reviewers in the cover letter.",
                             "quote": "Suggest reviewers."}]  # fmt: skip
    assert "Name three reviewers in the cover letter." in err


# ------------------------------------------------------------------------------- packed


def _kinds(told: dict[str, Any]) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for one in told["pack"]["files"]:
        found.setdefault(one["kind"], []).append(one["name"])
    return found


@pandoc
def test_a_paper_with_no_letter_is_packed_and_it_is_said(said: Callable[..., Said]) -> None:
    code, told, err = said("submit", "--offline")
    assert code == 0 and "covering-letter" not in _kinds(told), err
    (says,) = [one["says"] for one in told["before_sending"] if one["code"] == "covering-letter"]
    assert "manuscript-guard covering-letter --begin" in says


@pandoc
def test_the_letter_is_packed_as_a_word_file_with_its_numbers_filled_in(
    said: Callable[..., Said], project: Path
) -> None:
    _finished(project)
    _related(project)
    build_runs.add(project / LETTER, "It follows our preprint, An earlier look at hepatic injury.")
    build_runs.add(project / LETTER, "<!-- ask Ada\n\nabout this -->\n\nThank you<!-- both -->.")
    code, told, err = said("submit", "--offline")
    assert code == 0, err
    assert _kinds(told)["covering-letter"] == ["covering-letter.md", "covering-letter.docx"]
    assert not {"covering-letter", "earlier-output"} & {
        one["code"] for one in told["before_sending"]}  # fmt: skip
    pack = project / "build" / "submission"
    words = docx_text(pack / "covering-letter.docx")
    value = load_values(project)["results.ror.point"].display
    for text in (words, (pack / "covering-letter.md").read_text(encoding="utf-8")):
        assert f"an odds ratio of {value}." in text and "{{" not in text
        assert JOURNAL in text and "Thank you." in text
        assert "ask Ada" not in text and "about this" not in text and "both" not in text


def load_values(root: Path) -> dict:
    from manuscript_guard.contracts import load_namespace

    return load_namespace(load_project(root)[0])[0]


@pandoc
def test_a_gap_stops_the_pack_and_an_unchecked_one_holds_no_word_letter(
    said: Callable[..., Said], project: Path
) -> None:
    _begin(project)
    code, told, _err = said("submit", "--offline")
    assert code == 1 and told["pack"] is None
    assert "letter-gap" in {one["code"] for one in told["findings"]}
    code, told, err = said("submit", "--offline", "--skip-checks")
    assert code == 0, err
    assert _kinds(told)["covering-letter"] == ["covering-letter.md"]
    (gone,) = [one["says"] for one in told["not_packed"] if one["kind"] == "covering-letter"]
    assert gone.startswith("covering-letter.docx is not packed")


@pandoc
def test_a_letter_that_cannot_be_read_is_said_and_the_rest_is_packed(
    said: Callable[..., Said], project: Path
) -> None:
    _finished(project).write_bytes(b"Dear Editor,\n\xff\xfe\x00\n")
    code, told, err = said("submit", "--offline", "--skip-checks")
    assert code == 0, err
    assert "covering-letter" not in _kinds(told) and "manifest" in _kinds(told)
    (gone,) = [one["says"] for one in told["not_packed"] if one["kind"] == "covering-letter"]
    assert gone.startswith("the covering letter is not packed")
    assert "covering-letter" not in {one["code"] for one in told["before_sending"]}


@pandoc
def test_a_letter_changed_since_the_pack_is_one_of_the_changes_said(project: Path) -> None:
    from manuscript_guard.running import run_all

    path = _finished(project)
    assert main(["submit", str(project), "--offline"]) == 0
    stale = [one for one in run_all(project, stage="submission")[0].findings
             if one.code == "pack-stale"]  # fmt: skip
    assert stale == []
    build_runs.add(path, "One word more.")
    (stale,) = [one for one in run_all(project, stage="submission")[0].findings
                if one.code == "pack-stale"]  # fmt: skip
    assert "covering-letter.md" in stale.message


# ------------------------------------------------------------------------------- the app


def test_the_letter_is_listed_with_the_texts_read_and_saved(project: Path) -> None:
    from manuscript_guard.serve import texts

    _begin(project)
    listed = texts.files(texts.Asked(project))["files"]
    assert [(one["file"], one["part"]) for one in listed][-1] == (LETTER, "letter")
    assert all(one["part"] != "letter" for one in listed[:-1])
    read = texts.read(texts.Asked(project, LETTER))
    said = texts.reworded(texts.Asked(
        project, LETTER, read["text"].replace("Dear Editor,", "Dear Editor, it has 31 pages."),
        read["digest"]))  # fmt: skip
    assert not said["report"]["ok"]
    texts.save(texts.Asked(project, LETTER, read["text"] + "More.\n", read["digest"]))
    assert (project / LETTER).read_text(encoding="utf-8").endswith("More.\n")


def test_no_model_proposes_what_the_letter_says(project: Path) -> None:
    from manuscript_guard.serve import proposed

    _begin(project)
    answer = proposed.asked(project, LETTER, "Dear Editor, this is a landmark study.\n")
    assert not answer.allowed and "the covering letter" in answer.why


def test_a_letter_is_no_part_of_the_package(project: Path, capsys: Any) -> None:
    _finished(project)
    capsys.readouterr()
    main(["package", str(project), "--dry-run"])
    assert "covering-letters" not in capsys.readouterr().out


def test_next_offers_to_begin_the_letter_where_there_is_none(project: Path, capsys: Any) -> None:
    def offered() -> list[str]:
        capsys.readouterr()
        main(["next", str(project), "--all", "--json", "--stage", "submission"])
        return [one["id"] for one in json.loads(capsys.readouterr().out)["actions"]]

    assert "optional:covering-letter" in offered()
    _begin(project)
    assert "optional:covering-letter" not in offered()
