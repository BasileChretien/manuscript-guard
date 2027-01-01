"""`manuscript-guard next`: one rule each, the order, the routes and the commands.

`decide` is a pure function of a `State`, so each rule is held on the smallest state that
calls for it. What `inspect` reads is held on copies of the example, each changed the way a
project goes wrong, and the example itself is read with nothing written.
"""

from __future__ import annotations

import ast
import functools
import importlib.util
import json
import random
import re
import sys
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from manuscript_guard import guide
from manuscript_guard.cli import build_parser, main
from manuscript_guard.contracts import load_project
from manuscript_guard.contracts._schema import load_schema
from manuscript_guard.findings import FAIL, INFO, WARN, Finding
from manuscript_guard.guide import (
    AUTHORS_ONLY,
    NO_ACTION,
    NO_PROJECT,
    UNREADABLE,
    Checker,
    State,
    decide,
    route_of,
    shown,
    to_dict,
)
from manuscript_guard.guide.model import MISSING, PLACEHOLDER
from manuscript_guard.guide.routes import (
    NO_ROUTE,
    PERSON_ONLY,
    ROUTES,
    audited_route,
    said_route,
)
from manuscript_guard.policy import STAGES

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_plugin import described_codes, skill_names  # noqa: E402

SRC = Path(__file__).resolve().parent.parent / "src" / "manuscript_guard"
TOOLS = Path(__file__).resolve().parent.parent / "tools"
DESIGNS = (("cohort", "cohort study", ("STROBE", "RECORD")),
           ("trial", "randomised trial", ("CONSORT",)))  # fmt: skip


def settled(root: Path, **given) -> State:
    """A project whose four choices are made, so that only the rule under test speaks."""
    defaults = dict(root=root, cwd=root, target_journal="demo", english_variant="en-GB",
                    reporting_guidelines=("STROBE",), study_type="cohort", study_types=DESIGNS,
                    journals=("demo",))  # fmt: skip
    return State(**{**defaults, **given})


def at(root: Path, gate: str, code: str, severity: str = FAIL, file: str = "manuscript/main.md",
       line: int | None = 3) -> Finding:  # fmt: skip
    return Finding(gate=gate, code=code, message=f"{code} here", severity=severity,
                   path=root / file, line=line)  # fmt: skip


def rules(actions) -> list[str]:
    return [action.rule for action in actions]


def of(state: State, rule: str) -> list:
    """The actions of one rule, out of all `decide` says of `state`."""
    return [action for action in decide(state) if action.rule == rule]


def every_argv(actions) -> list[tuple[str, ...]]:
    found = [action.argv for action in actions if action.argv is not None]
    for action in actions:
        if action.choice is not None:
            found += [option.argv for option in action.choice.options]
    return found


# ------------------------------------------------------------------------- one per rule


def test_a_gate_that_could_not_run_comes_first(tmp_path: Path) -> None:
    state = settled(tmp_path, findings=(
        at(tmp_path, "G6", "model-artefact"), at(tmp_path, "G2", "gate-errored", line=None)))
    actions = decide(state)
    assert actions[0].rule == "cannot-check" and actions[0].tier == 0
    assert actions[0].codes == ("gate-errored",)


def test_an_unreadable_paper_yaml_is_the_one_thing_said(tmp_path: Path) -> None:
    actions = decide(State(kind=UNREADABLE, root=tmp_path, error="bad YAML", stage=None,
                           format=None))  # fmt: skip
    assert rules(actions) == ["cannot-check"]
    assert "bad YAML" in actions[0].why and actions[0].who == "author"


def test_no_project_offers_init_and_init_from(tmp_path: Path) -> None:
    state = State(kind=NO_PROJECT, root=tmp_path, cwd=tmp_path, stage=None, format=None,
                  candidates=("paper.docx", "draft.md", "thesis.tex"))  # fmt: skip
    (action,) = decide(state)
    assert action.rule == "start" and action.tier == 1
    options = {option.id: option.argv for option in action.choice.options}
    assert options["from:paper.docx"] == ("init", "--from", "paper.docx")
    assert options["latex:thesis.tex"] == ("init", "--latex")
    assert options["markdown:draft.md"] == ("init",)
    assert options["audit:paper.docx"] == ("audit", "paper.docx", "--against", "<OUTPUTS...>")
    assert action.choice.recommended == "from:paper.docx"


def test_authors_yaml_alone_offers_init(tmp_path: Path) -> None:
    (action,) = decide(State(kind=AUTHORS_ONLY, root=tmp_path, stage=None, format=None))
    assert action.rule == "start" and "authors.yaml" in action.choice.question
    assert {option.argv for option in action.choice.options} == {
        ("init", tmp_path.as_posix()), ("init", tmp_path.as_posix(), "--latex")}


def test_stale_results_come_before_what_reads_them(tmp_path: Path) -> None:
    state = settled(tmp_path, findings=(
        at(tmp_path, "G2", "unclassified-number"),
        at(tmp_path, "G1", "results-edited", file="results/a.json")))
    actions = decide(state)
    assert rules(actions)[:2] == ["stale-results", "provenance"]
    assert actions[0].skill == "results-binding" and actions[0].argv == ("verify",)


def test_the_plan_comes_after_the_results_and_before_the_numbers(tmp_path: Path) -> None:
    state = settled(tmp_path, findings=(at(tmp_path, "G2", "unclassified-number"),
                                        at(tmp_path, "G12", "no-analysis-plan", line=None),
                                        at(tmp_path, "G1", "script-newer")))  # fmt: skip
    assert rules(decide(state)) == ["stale-results", "plan", "provenance"]


def test_a_missing_profile_offers_writing_it_or_another_journal(tmp_path: Path) -> None:
    state = settled(tmp_path, target_journal="lancet", journals=("bmj",),
                    findings=(at(tmp_path, "G4", "journal-profile-missing", line=None),))
    (action,) = of(state, "choose-journal")
    assert action.skill == "journal-profile"
    assert action.choice.recommended == "profile"
    options = {option.id: option for option in action.choice.options}
    assert options["profile"].argv == ("journal", "--template", "lancet")
    # Replacing a journal is asked of the author: the guard on `set` asks it too.
    assert options["set:bmj"].argv == ("set", "target_journal", "bmj")
    assert options["set:bmj"].who == "ask-author"


def test_no_journal_from_drafting_offers_the_journals_there_are(tmp_path: Path) -> None:
    state = settled(tmp_path, target_journal=None, journals=("bmj",))
    (action,) = of(state, "choose-journal")
    assert action.choice.recommended == "set:bmj"
    assert [option.id for option in action.choice.options] == ["set:bmj", "new"]
    assert of(settled(tmp_path, target_journal=None, stage="analysis"), "choose-journal") == []


def test_the_english_offered_first_is_the_journals(tmp_path: Path) -> None:
    state = settled(tmp_path, english_variant=None, journal_english="en-US")
    (action,) = of(state, "choose-english")
    assert action.choice.recommended == "en-US"
    assert {option.argv for option in action.choice.options} == {
        ("set", "english_variant", "en-GB"), ("set", "english_variant", "en-US")}


def test_the_guideline_offered_is_the_designs(tmp_path: Path) -> None:
    state = settled(tmp_path, reporting_guidelines=(), study_type="trial")
    (action,) = of(state, "choose-guideline")
    assert action.choice.recommended == "CONSORT"
    assert action.choice.options[0].argv == ("set", "reporting_guideline", "CONSORT")
    # One the paper declares is kept beside the one added.
    state = settled(tmp_path, study_type="trial", findings=(
        at(tmp_path, "G8r", "reporting-guideline-for-design", WARN, line=None),))
    (action,) = of(state, "choose-guideline")
    assert action.choice.options[0].argv == ("set", "reporting_guideline", "STROBE", "CONSORT")


def test_an_undeclared_design_offers_each_design(tmp_path: Path) -> None:
    (action,) = of(settled(tmp_path, study_type=None, stage="design"), "choose-study-type")
    assert action.choice.recommended is None
    assert [option.argv for option in action.choice.options] == [
        ("set", "study_type", "cohort"), ("set", "study_type", "trial"),
        ("set", "study_type", "other")]  # fmt: skip


def test_a_design_none_of_the_table_s_is_offered_last_and_settles_the_choice(
    tmp_path: Path,
) -> None:
    """A narrative review is none of the designs the table holds, and the choice was asked
    of it at every run, since nothing it could set answered it."""
    (action,) = of(settled(tmp_path, study_type=None, stage="design"), "choose-study-type")
    other = action.choice.options[-1]
    assert other.id == "other" and other.label.startswith("None of these (")
    # Said beside it, so that an author whose study is one of them knows to choose it.
    assert "narrative review" in other.label
    # A cross-sectional study is a design of the table since its first new one.
    assert "cross-sectional" not in other.label
    assert "case report" not in other.label
    # A descriptive case series is one since 2026-11-28 (Basile, 2026-11-27).
    assert "case series" not in other.label
    # And a qualitative study since 2026-11-28 (Basile, 2026-11-28).
    assert "qualitative study" not in other.label
    assert "seven sections every plan has" in other.effect
    assert of(settled(tmp_path, study_type="other", stage="design"), "choose-study-type") == []


def test_each_design_is_offered_with_what_makes_a_study_that_design(project: Path) -> None:
    """For an author who does not know a design's name: `next` says beside each one what
    makes a study that design, from the table's `describes`, as its label in the text and
    the JSON alike (DESIGN.md, "One set of plan questions", answer 5)."""
    from manuscript_guard.gates.design import study_types
    from manuscript_guard.guide.reading import described

    (action,) = [a for a in decide(guide.inspect(project)) if a.rule == "choose-study-type"]
    labels = {option.id: option.label for option in action.choice.options}
    for key, kind in study_types().items():
        assert labels[key] == described(kind["label"], kind["describes"]), key
        assert " ".join(kind["describes"].split()) in labels[key] and labels[key].count("(") == 1
    # A label with brackets of its own takes the words inside them.
    assert described("self-controlled design (case series)", "each person") == (
        "self-controlled design (case series; each person)")
    assert described("cohort study", "people followed") == "cohort study (people followed)"
    assert described("cohort study", None) == "cohort study"


def test_none_of_the_designs_is_offered_to_the_agent(tmp_path: Path) -> None:
    """Known gaps (round 1 of #502): "None of these" is offered as the table's designs are, for
    the agent to choose, though settling that a study fits none of them may be the author's
    to say."""
    from manuscript_guard.guide.model import AGENT

    (action,) = of(settled(tmp_path, study_type=None, stage="design"), "choose-study-type")
    assert [option.who for option in action.choice.options] == [AGENT] * 3


def test_a_design_none_of_the_table_s_is_offered_every_guideline(tmp_path: Path) -> None:
    """As a paper that names no design is: `other` has no guideline of its own to put first."""
    asked = {}
    for design in (None, "other"):
        (action,) = of(settled(tmp_path, reporting_guidelines=(), study_type=design),
                       "choose-guideline")  # fmt: skip
        asked[design] = (action.choice.recommended,
                         [option.argv for option in action.choice.options])  # fmt: skip
    assert asked["other"] == asked[None]
    assert asked["other"][0] is None


def test_the_choices_come_in_their_order(tmp_path: Path) -> None:
    state = settled(tmp_path, target_journal=None, english_variant=None,
                    reporting_guidelines=(), study_type=None)  # fmt: skip
    assert rules(decide(state)) == ["choose-journal", "choose-english", "choose-guideline",
                                    "choose-study-type", "advance"]  # fmt: skip


def test_a_number_one_value_reads_as_is_bound_by_its_own_command(tmp_path: Path) -> None:
    state = settled(tmp_path, bindable={"manuscript/main.md:3": "{{results.n}}"}, findings=(
        at(tmp_path, "G2", "unclassified-number"),
        at(tmp_path, "G2", "unclassified-number", line=9)))
    first, rest = decide(state)
    assert first.id == "provenance:bind:manuscript/main.md:3" and first.who == "ask-author"
    assert first.argv == ("bind", "--apply", "--only", "manuscript/main.md:3")
    assert rest.id == "provenance:unclassified-number" and rest.argv == ("bind",)
    assert rest.count == 1


def test_another_failure_goes_to_its_codes_skill(tmp_path: Path) -> None:
    (action,) = decide(settled(tmp_path, findings=(at(tmp_path, "G6", "model-artefact"),)))
    assert (action.rule, action.tier, action.skill) == ("failures", 6, "manuscript-writing")


def test_a_code_no_route_names_goes_to_its_gate(tmp_path: Path) -> None:
    (action,) = decide(settled(tmp_path, findings=(at(tmp_path, "G9", "never-heard-of"),)))
    assert action.skill == "methods-writer" and action.argv == ("check",)
    assert "No route names never-heard-of" in action.why


def test_an_open_round_of_checks_is_named_from_internal_review(tmp_path: Path) -> None:
    state = settled(tmp_path, stage="internal-review", checker=Checker(10, 2, 1, 0))
    action = next(a for a in decide(state) if a.rule == "co-author-checks")
    assert action.tier == 7 and action.argv == ("checker", "status")
    assert "2 of 10" in action.title
    assert not [a for a in decide(settled(tmp_path, checker=Checker(10, 2, 1, 0)))
                if a.rule == "co-author-checks"]  # drafting  # fmt: skip


def test_warnings_are_one_action_per_skill(tmp_path: Path) -> None:
    state = settled(tmp_path, findings=(
        at(tmp_path, "G14", "spelling-variant", WARN), at(tmp_path, "G6", "ai-phrasing", WARN),
        at(tmp_path, "G10", "figure-review-finding", WARN)))
    warned = [a for a in decide(state) if a.rule == "warnings"]
    assert sorted(a.skill for a in warned) == ["figure-review", "manuscript-writing"]
    writing = next(a for a in warned if a.skill == "manuscript-writing")
    assert writing.codes == ("ai-phrasing", "spelling-variant") and writing.count == 2


def test_moving_on_is_offered_when_nothing_fails(tmp_path: Path) -> None:
    state = settled(tmp_path, deferred={"internal-review": 3})
    (action,) = decide(state)
    assert action.rule == "advance" and action.choice.recommended == "preview"
    preview, move = action.choice.options
    assert preview.argv == ("check", "--stage", "internal-review")
    assert "3 findings" in preview.effect
    assert move.argv == ("set", "stage", "internal-review") and move.who == "ask-author"
    assert decide(settled(tmp_path)) and decide(settled(tmp_path))[0].choice.recommended == "move"
    assert decide(settled(tmp_path, stage="submission", format="latex"))[0].rule == "optional"


def test_a_view_of_an_earlier_stage_moves_nothing(tmp_path: Path) -> None:
    """paper.yaml says submission, and `next --stage drafting` is a view of drafting: no
    `set stage internal-review`, which would move the paper back."""
    view = settled(tmp_path, stage="drafting", declared_stage="submission")
    assert of(view, "advance") == []
    assert not [w for w in every_argv(decide(view)) if w[:2] == ("set", "stage")]
    assert of(settled(tmp_path, stage="drafting", declared_stage="internal-review"),
              "advance") == []  # fmt: skip
    # A view of a later stage moves from the declared one, never past the next.
    (ahead,) = of(settled(tmp_path, stage="internal-review", declared_stage="drafting"),
                  "advance")  # fmt: skip
    assert ahead.choice.options[1].argv == ("set", "stage", "internal-review")


def test_the_english_replaced_is_asked_of_the_author(tmp_path: Path) -> None:
    state = settled(tmp_path, findings=(
        at(tmp_path, "G4", "english-variant-mismatch", line=None),))
    (action,) = of(state, "choose-english")
    assert [(o.id, o.who) for o in action.choice.options] == [("en-US", "ask-author")]
    (first,) = of(settled(tmp_path, english_variant=None), "choose-english")
    assert {o.who for o in first.choice.options} == {"agent"}


def test_a_warning_with_a_command_and_no_skill_names_the_command(tmp_path: Path) -> None:
    state = settled(tmp_path, findings=(at(tmp_path, "G1", "document-stale", WARN),))
    (action,) = of(state, "warnings")
    assert action.skill is None and action.argv == ("build",)
    assert "manuscript-guard build" in action.title and "no route" not in action.title


def test_the_command_shown_is_quoted_for_the_prompt_it_is_typed_at() -> None:
    words = ("audit", "C:/My papers/a.docx", "--against", "<OUTPUTS...>")
    assert shown(words, windows=True) == (
        'manuscript-guard audit "C:/My papers/a.docx" --against <OUTPUTS...>')
    assert shown(words, windows=False) == (
        "manuscript-guard audit 'C:/My papers/a.docx' --against <OUTPUTS...>")


def test_a_word_cmd_exe_would_split_is_quoted_and_one_it_cannot_take_is_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Round 2: `C:/R&D/p` was shown bare, and cmd.exe ran `D/p` as a second command."""
    for word in ("C:/R&D/p", "a|b", "a<b", "a>b", "a^b", "f(1)", "a\tb"):
        assert shown(("check", word), windows=True) == f'manuscript-guard check "{word}"'
    assert shown(("check", "C:/a b" + chr(92)), windows=True) == (
        'manuscript-guard check "C:/a b' + chr(92) * 2 + '"')
    # `%` is left as it is (a known gap), and a `"` alone is escaped as list2cmdline does.
    assert shown(("check", "C:/100%/p"), windows=True) == "manuscript-guard check C:/100%/p"
    assert shown(("set", "x", 'a"b'), windows=True) == "manuscript-guard set x a" + chr(92) + '"b'
    # A word holding `"` beside a metacharacter is a value no quoting gives cmd.exe safely.
    refused = ("set", "reporting_guideline", 'R"&D')
    assert shown(refused, windows=True) is None
    assert shown(refused, windows=False) is not None
    from manuscript_guard.guide import model, say

    monkeypatch.setattr(say, "shown", lambda words: model.shown(words, windows=True))
    state = settled(tmp_path, reporting_guidelines=('R"&D',), findings=(
        at(tmp_path, "G5", "reporting-guideline-for-design", line=None),))
    actions = decide(state)
    text = say.render(state, actions, every=True)
    assert "which cmd.exe cannot be given safely" in text
    assert "manuscript-guard set reporting_guideline" not in text
    VALIDATOR.validate(say.to_dict(state, actions))


def test_a_command_is_shown_for_cmd_exe_not_powershell() -> None:
    """A known gap (DESIGN.md, Known gaps, "`next` quotes a command for `cmd.exe`, not
    PowerShell, and leaves `%` as it is."): two `%` are left as they are, bare and inside the
    double quotes a space calls for, and a word PowerShell reads as an array or a splat is
    shown bare."""
    assert shown(("check", "C:/%USERPROFILE%/p"), windows=True) == (
        "manuscript-guard check C:/%USERPROFILE%/p")
    assert shown(("check", "C:/My %TEMP%/p"), windows=True) == (
        'manuscript-guard check "C:/My %TEMP%/p"')
    assert shown(("check", "a,b"), windows=True) == "manuscript-guard check a,b"
    assert shown(("set", "x", "@notes"), windows=True) == "manuscript-guard set x @notes"
    # The other side: a metacharacter of cmd.exe's is quoted, `,` and `@` are not among them.
    assert shown(("check", "a&b"), windows=True) == 'manuscript-guard check "a&b"'


def test_the_text_says_which_actions_are_the_authors(tmp_path: Path) -> None:
    """Round 2: an author's action printed its title, reason and skill, and only options
    said who runs them."""
    from manuscript_guard.guide.say import render

    state = settled(tmp_path, findings=(
        at(tmp_path, "G7", "attestation-not-human"),
        at(tmp_path, "G11", "open-major-finding", file="review/panel-1.yaml")))
    text = render(state, decide(state), every=True)
    assert "the author decides it, or runs it" in text  # no command
    assert "run: manuscript-guard review  (the author runs it)" in text
    agents = settled(tmp_path, findings=(at(tmp_path, "G6", "model-artefact"),))
    assert "author" not in render(agents, decide(agents), every=True).split("\n", 3)[3]
    # A choice says who runs each option, and some are the agent's (fix-only round).
    moving = settled(tmp_path, stage="internal-review")
    text = render(moving, decide(moving), every=True)
    assert "1) " in text and "an agent may draft it, not do it" not in text


def test_an_earlier_view_with_nothing_to_do_says_it_is_a_view(tmp_path: Path) -> None:
    from manuscript_guard.guide.say import render

    view = settled(tmp_path, stage="drafting", declared_stage="submission")
    assert decide(view) == []
    assert "Nothing to do at this view" in render(view, [])
    assert "Nothing to do: every gate" in render(settled(tmp_path, stage="submission"), [])


def test_the_optional_steps_are_those_the_tool_has(tmp_path: Path) -> None:
    ids = {a.id for a in decide(settled(tmp_path, stage="internal-review"))}
    assert ids == {"advance", "optional:review", "optional:checker", "optional:build",
                   "optional:package", "optional:approve"}
    ids = {a.id for a in decide(settled(tmp_path, stage="submission"))}
    assert {"optional:submit", "optional:proof"} <= ids and "advance" not in ids
    # A LaTeX manuscript: the checker and proof read only Markdown.
    ids = {a.id for a in decide(settled(tmp_path, stage="submission", format="latex"))}
    assert "optional:checker" not in ids and "optional:proof" not in ids


def test_a_program_the_project_lacks_is_one_optional_step_at_every_stage(tmp_path: Path) -> None:
    """Only `next` names a missing program unasked (Basile, 2026-12-11): one optional step, at
    drafting as at submission and whatever fails, first of its tier, whose install is the
    author's yes."""
    lacking = (("pandoc", "pandoc"), ("zotero", "Zotero"), ("poppler", "poppler"))
    failing = settled(tmp_path, stage="drafting", programs=lacking,
                      findings=(at(tmp_path, "G6", "model-artefact", FAIL),))  # fmt: skip
    (action,) = [a for a in decide(failing) if a.id == "optional:programs"]
    assert (action.rule, action.tier, action.who) == ("optional", 10, "author")
    assert action.title.endswith(": pandoc, Zotero and poppler")
    assert "doctor" in action.why and action.argv is None
    options = {option.id: option for option in action.choice.options}
    assert (options["doctor"].argv, options["doctor"].who) == (("doctor",), "agent")
    assert (options["install"].argv, options["install"].who) == (("doctor", "--install"), "author")
    assert options["install"].label == "Install them"
    assert action.choice.recommended == "doctor"
    one = settled(tmp_path, stage="submission", programs=lacking[:1])
    ids = [a.id for a in decide(one)]
    assert ids.index("optional:programs") == ids.index("optional:review") - 1
    assert [a.title for a in decide(one) if a.id == "optional:programs"][0].endswith(": pandoc")
    # Elsewhere, where `next` named the project's folder, so do the commands.
    away = settled(tmp_path, stage="drafting", programs=lacking, cwd=tmp_path / "elsewhere")
    (action,) = [a for a in decide(away) if a.id == "optional:programs"]
    assert action.choice.options[1].argv == ("doctor", tmp_path.as_posix(), "--install")
    assert "optional:programs" not in {a.id for a in decide(settled(tmp_path, stage="drafting"))}


def _small_paper(root: Path) -> Path:
    (root / "manuscript").mkdir(parents=True)
    (root / "paper.yaml").write_text("title: A paper\nstage: drafting\n", encoding="utf-8")
    (root / "manuscript" / "main.md").write_text("# Results\n", encoding="utf-8")
    return root


def _empty_machine(home: Path):
    """A machine with nothing on it, on which no program may be run."""
    from manuscript_guard.doctor import probe

    def never(*_args, **_kwargs):
        raise AssertionError("a program was run")

    return probe.Machine(system=probe.LINUX, which=lambda _name: None, run=never, env={},
                         home=home, exists=lambda _path: False, zotero_ping=lambda: False,
                         better_bibtex=never, has_module=lambda _name: False)  # fmt: skip


def test_next_finds_what_the_project_needs_as_doctor_does_and_runs_no_program(
    tmp_path: Path,
) -> None:
    from manuscript_guard.guide.reading import with_programs

    root = _small_paper(tmp_path / "paper")
    state = with_programs(settled(root), _empty_machine(tmp_path / "home"))
    assert state.programs == (("pandoc", "pandoc"), ("zotero", "Zotero"),
                              ("better-bibtex", "Better BibTeX"), ("poppler", "poppler"))
    # Only a project is asked about: elsewhere nothing is needed, only listed by `doctor`.
    for kind in (NO_PROJECT, AUTHORS_ONLY, UNREADABLE):
        alone = State(kind=kind, root=root, cwd=root)
        assert with_programs(alone, _empty_machine(tmp_path / "home")) is alone


def test_next_leaves_an_renv_project_s_r_packages_to_renv_as_doctor_does(tmp_path: Path) -> None:
    from manuscript_guard.guide.reading import with_programs

    root = _small_paper(tmp_path / "paper")
    (root / "analysis").mkdir()
    (root / "analysis" / "01.R").write_text("x <- 1\n", encoding="utf-8")

    def keys() -> list[str]:
        machine = _empty_machine(tmp_path / "home")
        return [key for key, _label in with_programs(settled(root), machine).programs]

    assert "r" in keys() and "r-packages" in keys()
    (root / "renv.lock").write_text("{}", encoding="utf-8")
    assert "r" in keys() and "r-packages" not in keys()


def test_a_machine_that_cannot_be_read_is_a_note_and_next_still_decides(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from dataclasses import replace

    from manuscript_guard.guide.reading import with_programs

    monkeypatch.delenv("MANUSCRIPT_GUARD_DEBUG", raising=False)

    def broken(_name):
        raise OSError("no PATH to read")

    machine = replace(_empty_machine(tmp_path), which=broken)
    state = with_programs(settled(_small_paper(tmp_path / "paper")), machine)
    assert state.programs == ()
    assert any(note.startswith("which programs this computer has could not be read")
               for note in state.notes)  # fmt: skip


def test_next_names_a_missing_program_and_the_suite_keeps_it_from_this_machine(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from manuscript_guard.doctor import probe
    from manuscript_guard.guide.reading import NO_PROGRAMS

    root = _small_paper(tmp_path / "paper")
    monkeypatch.setattr(probe, "here", lambda: _empty_machine(tmp_path / "home"))

    def said() -> set[str]:
        assert main(["next", str(root), "--json"]) == 0
        return {action["id"] for action in json.loads(capsys.readouterr().out)["actions"]}

    assert "optional:programs" not in said()  # the suite sets NO_PROGRAMS
    monkeypatch.delenv(NO_PROGRAMS)
    assert "optional:programs" in said()


def test_only_next_looks_for_programs() -> None:
    """`check`, the hooks and the status line decide without them (Basile, 2026-12-11): the
    calls that read them are `next`'s and, for the same answer, `check --next`'s."""
    callers = set()
    for path in SRC.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for call in ast.walk(node):
                if isinstance(call, ast.Call) and "with_programs" in (
                        getattr(call.func, "attr", None), getattr(call.func, "id", None)):
                    callers.add((path.name, node.name))
    assert callers == {("cli_setup.py", "cmd_next"), ("cli_checking.py", "cmd_check")}


def test_check_looks_for_programs_only_where_the_next_step_is_asked(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from manuscript_guard.guide import reading

    asked: list[str] = []
    monkeypatch.setattr(reading, "with_programs", lambda state: asked.append("asked") or state)
    assert main(["check", str(project)]) == 0 and not asked
    assert main(["check", str(project), "--next"]) == 0 and asked == ["asked"]


def test_next_lists_the_works_with_no_stored_source_before_the_co_author_s_page(
    tmp_path: Path,
) -> None:
    wanted = tuple((f"work{n}", f"https://doi.org/10.1000/{n}" if n else "") for n in range(12))
    actions = decide(settled(tmp_path, stage="internal-review", sources_wanted=wanted))
    ids = [a.id for a in actions]
    assert ids.index("optional:sources") == ids.index("optional:checker") - 1
    (action,) = [a for a in actions if a.id == "optional:sources"]
    assert (action.tier, action.skill, action.who) == (10, "literature-verify", "agent")
    assert "sync-sources" in action.argv
    assert action.title.startswith("Store the sources of 12 cited works")
    assert "@work0 (no DOI)" in action.why and "@work1 (https://doi.org/10.1000/1)" in action.why
    assert "and 2 more" in action.why and "work10" not in action.why
    # Round 1 of #1051: G7 holds it from internal review, so "none is required" is not said.
    assert "none is required by a gate" not in action.why
    assert "fails it at submission" in action.why
    assert "optional:sources" not in {
        a.id for a in decide(settled(tmp_path, stage="internal-review"))}
    failing = settled(tmp_path, stage="internal-review", sources_wanted=wanted,
                      findings=(at(tmp_path, "G6", "model-artefact", FAIL),))
    assert "optional:sources" not in {a.id for a in decide(failing)}


def test_the_works_wanted_are_read_from_internal_review_on(project: Path) -> None:
    (project / "literature" / "sources" / "fictionalClassSignal2019.txt").unlink()
    assert guide.inspect(project, stage="drafting").sources_wanted == ()
    assert _wanted(project) == (("fictionalClassSignal2019", ""),)


def _wanted(project: Path) -> tuple:
    from manuscript_guard.guide.reading import _sources_wanted

    return _sources_wanted(load_project(project)[0], "markdown", "internal-review", [])


def test_a_work_whose_exception_counts_is_not_wanted(project: Path) -> None:
    """The example's signal is held as its abstract alone, and its exception, signed, says the
    abstract stands in (Basile, 2026-12-11): it is not asked for again. Without the exception,
    it is."""
    assert _wanted(project) == ()
    (project / "literature" / "exceptions.yaml").unlink()
    assert _wanted(project) == (("fictionalClassSignal2019", ""),)


def test_a_work_whose_copy_is_recorded_on_another_computer_is_not_wanted(project: Path) -> None:
    """Round 1 of #900: a fresh clone was told that no source is stored for any work."""
    import subprocess

    from manuscript_guard.literature import copies

    path = project / "literature" / "sources" / "fictionalHepaticCohort2021.txt"
    loaded = load_project(project)[0]
    sha, size = copies.digest(path)
    copies.write_record(loaded, {path.name: {
        "key": "fictionalHepaticCohort2021", "sha256": sha, "bytes": size, "from": "author",
        "copied": "2026-11-30"}})  # fmt: skip
    path.unlink()
    key = "fictionalHepaticCohort2021"
    assert key in dict(_wanted(project))
    subprocess.run(["git", "init", "-q", str(project)], check=True)
    (project / ".gitignore").write_text("literature/sources/*\n", encoding="utf-8")
    assert key not in dict(_wanted(project))


def test_the_status_line_does_not_read_the_works_wanted(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Round 1 of #900: the step is never the first, so the session's start does not pay for it;
    and where something fails, `next` does not either."""
    from manuscript_guard.guide import reading

    read = []
    monkeypatch.setattr(reading, "_sources_wanted", lambda *_args: read.append(1) or ())
    loaded = load_project(project)[0]
    state = reading.from_run(loaded, _NoFindings, "internal-review", {}, None, cwd=project)
    state(True, True)
    assert not read
    reading._project_state(loaded, (), "internal-review", {}, None, project)
    assert len(read) == 1
    failing = (at(project, "G6", "model-artefact", FAIL),)
    reading._project_state(loaded, failing, "internal-review", {}, None, project)
    assert len(read) == 1


class _NoFindings:
    findings = ()


def test_tier_10_offers_a_deposit_and_where_asked_for_the_communications(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """At submission the optional steps hold `deposit`, as a dry run of the release for
    Zenodo or of the preprint for medRxiv, and `communicate status` where paper.yaml opts into
    communicating, not otherwise; neither before submission (F16 of the Known-gaps triage).
    The checker's fields in `next --json` are the four numbers of `checker status`."""
    actions = decide(settled(tmp_path, stage="submission"))
    assert {a.id for a in actions} == {
        "optional:review", "optional:checker", "optional:build", "optional:package",
        "optional:approve", "optional:submit", "optional:proof", "optional:deposit"}  # fmt: skip
    (deposit,) = [a for a in actions if a.id == "optional:deposit"]
    assert deposit.who == "author"
    assert [w for w in every_argv(actions) if w[:1] == ("deposit",)] == [
        ("deposit", "--target", "zenodo", "--bundle", "release", "--dry-run"),
        ("deposit", "--target", "medrxiv", "--bundle", "preprint", "--dry-run")]
    assert not [w for w in every_argv(actions) if w[:1] == ("communicate",)]
    asked = decide(settled(tmp_path, stage="submission", communication=True))
    assert [w for w in every_argv(asked) if w[:1] == ("communicate",)] == [
        ("communicate", "status")]
    earlier = decide(settled(tmp_path, stage="internal-review", communication=True))
    assert not [w for w in every_argv(earlier) if w[:1] in (("deposit",), ("communicate",))]
    # The checker's fields, beside what `checker status` says of the same round.
    (project / "checks").mkdir()
    (project / "checks" / "decisions.csv").write_text(
        "when,by,id,group,title,status,note,digest,bundle\n"
        "2026-10-28,Ada,gone,values,Gone,ok,,,\n", encoding="utf-8")  # fmt: skip
    assert main(["next", str(project), "--json", "--stage", "internal-review"]) == 0
    fields = json.loads(capsys.readouterr().out)["checker"]
    assert main(["checker", "status", str(project)]) == 0
    status = capsys.readouterr().out
    counted = re.search(r"(\d+) item\(s\); (\d+) nobody has answered", status)
    stale = re.search(r"(\d+) answer\(s\) are about text that has changed since", status)
    assert counted is not None, status
    assert fields == {"items": int(counted[1]), "outstanding": int(counted[2]),
                      "stale": int(stale[1]) if stale else 0,
                      "disagreements": status.count("disagreement on ")}  # fmt: skip


# ------------------------------------------------------------------------- properties

_CODES = (("G1", "results-edited"), ("G12", "plan-section-missing"),
          ("G2", "unclassified-number"), ("G7", "quote-not-in-source"),
          ("G6", "model-artefact"), ("G14", "spelling-variant"), ("G4", "journal-profile-missing"),
          ("G0", "gate-errored"), ("G9", "methods-drift"), ("G11", "no-review"))  # fmt: skip


def drawn(rng: random.Random, root: Path) -> State:
    findings = tuple(
        at(root, gate, code, rng.choice((FAIL, WARN, INFO)),
           file=f"manuscript/{rng.randint(1, 3)}.md", line=rng.randint(1, 40))
        for gate, code in rng.sample(_CODES, rng.randint(0, len(_CODES)))
        for _ in range(rng.randint(1, 3))
    )  # fmt: skip
    return settled(
        root, stage=rng.choice(STAGES), findings=findings,
        declared_stage=rng.choice((None, *STAGES)),
        format=rng.choice(("markdown", "latex")),
        deferred={stage: rng.randint(1, 4) for stage in rng.sample(STAGES, rng.randint(0, 2))},
        target_journal=rng.choice((None, "demo")), english_variant=rng.choice((None, "en-GB")),
        checker=rng.choice((None, Checker(5, 1, 0, 1))),
    )  # fmt: skip


def test_the_first_action_reads_the_slow_parts_only_where_they_change_it(
    tmp_path: Path,
) -> None:
    """Round 1 of #466: the status line decided on the whole state, and classified every
    number a second time to find the bindable places. `first_action` reads them, and the
    co-authors' round, only where the first action can turn on them, and says what `decide`
    says first of the whole state. Without the second reading it would not, in both ways."""
    rng = random.Random(19)
    differs = {"bindable": 0, "checker": 0}
    for _ in range(300):
        state = drawn(rng, tmp_path)
        places = sorted({f"{f.path.relative_to(tmp_path).as_posix()}:{f.line}"
                         for f in state.findings if f.code == "unclassified-number"})
        state = State(**{**vars(state), "bindable": {
            place: "{{results.n}}" for place in places if rng.random() < 0.5}})
        asked: list[tuple[bool, bool]] = []

        def read(bindable: bool, checker: bool, state=state, asked=asked) -> State:
            asked.append((bindable, checker))
            return State(**{**vars(state), "bindable": state.bindable if bindable else {},
                            "checker": state.checker if checker else None})

        whole = decide(state)
        expected = whole[0].id if whole else None
        first = guide.first_action(read)
        assert (first.id if first else None) == expected, state
        assert asked[0] == (False, False) and len(asked) <= 2, asked
        if whole and whole[0].tier < 5:
            assert len(asked) == 1, "nothing slow to read was needed"
        light = decide(State(**{**vars(state), "bindable": {}, "checker": None}))
        if (light[0].id if light else None) != expected:
            differs["bindable" if whole and whole[0].tier == 5 else "checker"] += 1
    # The draws hold states where reading neither part would have said the wrong thing.
    assert differs["bindable"] and differs["checker"], differs


def test_the_order_of_the_findings_changes_nothing(tmp_path: Path) -> None:
    rng = random.Random(7)
    for _ in range(40):
        state = drawn(rng, tmp_path)
        before = to_dict(state, decide(state))
        shuffled = list(state.findings)
        rng.shuffle(shuffled)
        again = State(**{**vars(state), "findings": tuple(shuffled)})
        assert to_dict(again, decide(again)) == before


def test_moving_on_is_offered_exactly_when_nothing_fails(tmp_path: Path) -> None:
    rng = random.Random(11)
    for _ in range(200):
        state = drawn(rng, tmp_path)
        failing = any(f.severity == FAIL for f in state.findings)
        declared = state.declared_stage or state.stage
        behind = STAGES.index(state.stage) < STAGES.index(declared)
        offered = "advance" in rules(decide(state))
        assert offered == (not failing and declared != "submission" and not behind), state
        # Never a move back, and never further than the stage after the declared one.
        moves = [w[2] for w in every_argv(decide(state)) if w[:2] == ("set", "stage")]
        assert all(STAGES.index(m) == STAGES.index(declared) + 1 for m in moves), state


def test_the_optional_steps_come_only_once_nothing_fails_from_internal_review(
    tmp_path: Path,
) -> None:
    rng = random.Random(13)
    for _ in range(200):
        state = drawn(rng, tmp_path)
        failing = any(f.severity == FAIL for f in state.findings)
        late = STAGES.index(state.stage) >= STAGES.index("internal-review")
        assert ("optional" in rules(decide(state))) == (late and not failing), state


def _filled(words: tuple[str, ...]) -> list[str]:
    """Each placeholder filled: `<NAME>` with one word, `<NAME...>` with two."""
    filled: list[str] = []
    for word in words:
        held = PLACEHOLDER.fullmatch(word)
        filled += (["1", "2"] if held.group(2) else ["1"]) if held else [word]
    return filled


def test_every_command_offered_parses(tmp_path: Path) -> None:
    rng = random.Random(17)
    states = [drawn(rng, tmp_path) for _ in range(60)]
    states += [State(kind=NO_PROJECT, root=tmp_path, stage=None, format=None,
                     candidates=("a b.docx", "c.md", "d.tex")),
               State(kind=AUTHORS_ONLY, root=tmp_path, stage=None, format=None),
               State(kind=UNREADABLE, root=tmp_path, stage=None, format=None, error="x"),
               settled(tmp_path, cwd=None, stage="submission", target_journal=None,
                       english_variant=None, reporting_guidelines=(), study_type=None,
                       bindable={"manuscript/main.md:3": "{{results.n}}"},
                       findings=(at(tmp_path, "G2", "unclassified-number", FAIL),))]  # fmt: skip
    parser = build_parser()
    seen = set()
    for state in states:
        for words in every_argv(decide(state)):
            seen.add(words[0])
            parser.parse_args(_filled(words))
            assert shown(words).startswith("manuscript-guard " + words[0])
    assert {"init", "audit", "set", "check", "bind", "review", "checker", "approve", "proof",
            "journal", "verify", "submit", "build", "package"} <= seen


def test_a_command_names_the_folder_where_next_was_run_elsewhere(tmp_path: Path) -> None:
    elsewhere = settled(tmp_path, cwd=tmp_path / "other", findings=(
        at(tmp_path, "G1", "results-edited"),))
    assert decide(elsewhere)[0].argv == ("verify", tmp_path.as_posix())
    (choice,) = of(settled(tmp_path, cwd=None, english_variant=None), "choose-english")
    assert choice.choice.options[0].argv[-2:] == ("--path", tmp_path.as_posix())


# ------------------------------------------------------------------------- the routes


@functools.cache
def _finding_codes():
    """`tools/finding_codes.py`, which reads the codes from the source and writes the list
    `serve` gives: the one walk, so that the codes routed here are the codes it lists."""
    spec = importlib.util.spec_from_file_location("finding_codes", TOOLS / "finding_codes.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    # Its dataclass looks itself up by its module's name.
    sys.modules.setdefault("finding_codes", module)
    spec.loader.exec_module(module)
    return module


@functools.cache
def reported_codes():
    """Every code the package reports, as far as reading its source says
    (`tools/finding_codes.py`, `read_source`). A code made at run time leaves its fixed
    start."""
    return _finding_codes().read_source(SRC)


def _routed(code: str) -> bool:
    return route_of(code) is not None or code in NO_ACTION or code in NO_ROUTE


def test_every_code_is_routed_or_asks_nothing() -> None:
    walk = reported_codes()
    assert len(walk.codes) > 400, "the walk found the codes"
    # Through a module constant, a conditional, a local name, a tuple unpacked, the keys of a
    # table it is looked up in, and a tuple such a table holds.
    assert {"design-reading-altered", "p-decision-error", "summary-not-reported",
            "file-lost", "figure-line-thin", "claim-moved", "reference-title-locked",
            "report-passage-claim-stronger"} <= walk.codes  # fmt: skip
    assert walk.gates["reference-title-locked"] == {"G7"}
    assert sorted(code for code in walk.codes if not _routed(code)) == []
    # A code made at run time is routed by the prefix it is made with.
    assert "design-" in walk.prefixes
    assert sorted(prefix for prefix in walk.prefixes if route_of(prefix + "x") is None) == []


def test_the_code_of_every_item_an_audit_prints_is_read() -> None:
    """An item of `audit`'s or `compare`'s own report is given its code directly, or by a
    helper: a new way of giving one that the walk does not follow is a code no list holds."""
    walk = reported_codes()
    assert walk.unread == []
    # Given directly, by a helper of another name, from a dict of another module, as the end of
    # an f-string, as a key, from a list the function adds to or an item taken out of one, and
    # by a class's field.
    assert {"abstract-conflict", "unreadable", "headings-read", "not-found-by-title",
            "comment-quote-gone", "question-no-abstract", "comment-quote-unchanged",
            "results-heading-unmatched", "entry-never-cited", "claim-stronger",
            "claim-weaker"} <= walk.codes  # fmt: skip
    from manuscript_guard.auditing.editor import KINDS

    assert {code for kind in KINDS for _gate, code in kind.codes} <= walk.codes


def test_a_code_nothing_answers_is_said_to_have_no_route() -> None:
    """A code that asks something no skill and no command answers has none, never one its first
    letters give it; and each code listed here is one the package reports."""
    walk = reported_codes()
    assert walk.codes >= NO_ROUTE
    assert sorted(code for code in NO_ROUTE if route_of(code) is not None) == []
    assert not NO_ROUTE & NO_ACTION and not NO_ROUTE & set(ROUTES)
    # What only `compare` says is of someone else's paper: "quote-" is the literature's.
    assert route_of("quote-of-v1") is None and route_of("quote-not-in-source") is not None
    assert {code for code, gates in walk.gates.items()
            if gates == {"compare"} and route_of(code) is not None} == set()  # fmt: skip


def test_a_finding_s_route_reads_more_than_its_code(tmp_path: Path) -> None:
    """A script changed since its run at the site that holds the data is answered there, and a
    literature file's repeated key in the literature."""
    from manuscript_guard.contracts.literature import LEDGER_FILE
    from manuscript_guard.gates.harvested import RECEIPT_CONTEXT

    def said(gate: str, code: str, name: str = "main.md", context: str | None = None):
        return said_route(Finding(gate=gate, code=code, message="m", path=tmp_path / name,
                                  context=context))  # fmt: skip

    assert said("G1", "script-newer", context=f"{RECEIPT_CONTEXT}x") == {
        "skill": "results-binding", "command": None, "who": "author"}  # fmt: skip
    assert said("G1", "script-newer") == {
        "skill": "results-binding", "command": ["verify"], "who": "agent"}  # fmt: skip
    assert said("G0", "duplicate-key", LEDGER_FILE)["skill"] == "literature-verify"
    assert said("G4", "abstract-not-found")["skill"] == "journal-profile"
    assert said("G15", "mean-sd-skewed")["skill"] == "results-binding"
    assert said("REWORDED", "claim-moved") is not None


def test_a_finding_of_an_audited_paper_has_no_project_s_route() -> None:
    """Round 1 of #1280: an audited paper is in no project, so a finding the audit shares with
    `check` is put right by the paper-audit skill, never by a command that acts on one."""
    from manuscript_guard.auditing.report import Item, question
    from manuscript_guard.findings import WARN

    audits = {"skill": "paper-audit", "command": None, "who": "agent"}
    for gate, code in (("audit", "abstract-not-found"), ("audit", "flow-broken"),
                       ("audit", "mean-sd-skewed"), ("G2", "cited-out-of-order"),
                       ("G7", "doi-unregistered"), ("G14", "abbreviation-undefined")):  # fmt: skip
        assert audited_route(Item("S", gate, code, "m", WARN, False)) == audits, code
    assert audited_route(question("S", "question-no-abstract", "m")) == {**audits, "who": "author"}
    for code in ("not-found-by-title", "headings-read"):
        assert audited_route(Item("S", "audit", code, "m", WARN, False)) is None, code
    # Whose action it is stays what the audit's own code says: `results-heading-unmatched`, a
    # heading only the author chooses, is no question of its.
    own = {code: route for code, route in ROUTES.items() if route.skill == "paper-audit"}
    assert own["results-heading-unmatched"].who == "author"
    for code, route in own.items():
        assert audited_route(Item("S", "audit", code, "m", WARN, False)) == route.as_dict(), code


def test_the_walk_says_where_it_cannot_read_an_item_s_code(tmp_path: Path) -> None:
    """By a name, on one side of a conditional or of one bound to a name, among arguments not
    written out, or through a helper, which takes it by a name of its own."""
    import ast

    codes = _finding_codes()
    source = """
def made(x, given):
    Item(S, gate="audit", code=worked_out(), message="m")
    Item(S, "audit", "a-b" if x else worked_out(), "m")
    Item(*given)
    Item(S, code="c-d", gate="audit", message="m")
    code = "e-f" if x else worked_out()
    Item(S, "audit", code, "m")
    noted(said="m", kind="g-h")
    noted(said="m", kind=worked_out())

def noted(kind, said):
    return Item(S, "audit", kind, said)
"""
    walk, tree = codes.Walk(), ast.parse(source)
    codes._items(tree, walk)
    codes._read_items(tree, {}, walk, "here")
    assert walk.unread == ["here:3", "here:4", "here:5", "here:8", "here:10"]
    assert walk.codes == {"a-b", "c-d", "e-f", "g-h"} and walk.gates["c-d"] == {"audit"}


def test_every_person_only_code_is_the_authors() -> None:
    """An agent may draft these; only the person the hint names signs, judges, attests,
    approves or reads, and an agent that wrote the name would pass the gate."""
    listed = {"attestation-not-human", "attestation-thin", "attestation-unsigned",
              "judgement-not-human",
              "currency-change-unanswered", "currency-decision-not-human",
              "currency-reply-not-a-person",
              "similar-decision-not-human", "data-source-not-a-person",
              # What a paper leaves out is its authors' to decide.
              "topic-decision-not-human",
              # Anybody who read the journal's page may say so, and an agent never does.
              "journal-rule-unconfirmed",
              "design-override-unsigned", "figures-not-seen", "journal-manual-unsigned",
              "approval-missing", "approval-stale", "source-exception-unsigned",
              # Round 2: a finding left as it stands records who decided (`overridden_by`).
              "comment-unanswered", "open-major-finding", "design-major-open"}  # fmt: skip
    assert listed == PERSON_ONLY
    assert {code: route_of(code).who for code in listed} == dict.fromkeys(listed, "author")
    assert listed <= reported_codes().codes


def test_a_person_only_failure_and_warning_are_the_authors(tmp_path: Path) -> None:
    state = settled(tmp_path, findings=(
        at(tmp_path, "G7", "attestation-not-human"),
        at(tmp_path, "G12", "similar-decision-not-human", WARN)))
    by_rule = {action.rule: action for action in decide(state)}
    assert by_rule["provenance"].who == "author"
    assert by_rule["warnings"].who == "author"


def test_one_person_only_warning_makes_its_group_the_authors(
    tmp_path: Path,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "One person-only warning makes its skill's group the
    author's."): warnings go one action to a skill, so a thin attestation beside a quote an
    agent may put right makes the one action `who: author`."""
    quote = at(tmp_path, "G7", "quote-not-in-source", WARN)
    (alone,) = of(settled(tmp_path, findings=(quote,)), "warnings")
    assert alone.skill == "literature-verify" and alone.who == "agent"
    thin = at(tmp_path, "G7", "attestation-thin", WARN, line=4)
    (grouped,) = of(settled(tmp_path, findings=(quote, thin)), "warnings")
    assert grouped.skill == "literature-verify" and grouped.who == "author"
    assert grouped.codes == ("attestation-thin", "quote-not-in-source")


def test_a_sign_off_warning_is_offered_models_never_sign(
    tmp_path: Path,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A G15 warning only a sign-off closes is offered as
    `models`."): `model-few-events` goes to methods-writer with `models`, the agent's, and no
    action or option `next` gives runs `sign`."""
    state = settled(tmp_path, findings=(at(tmp_path, "G15", "model-few-events", WARN),))
    actions = decide(state)
    (warned,) = of(state, "warnings")
    assert (warned.skill, warned.argv, warned.who) == ("methods-writer", ("models",), "agent")
    assert not [words for words in every_argv(actions) if words[:1] == ("sign",)]
    # The other side: `sign` is a command `next` could name.
    build_parser().parse_args(["sign", "--as", "A", "--finding", "x"])


def test_a_binding_in_a_table_is_sent_to_check_not_bind(tmp_path: Path) -> None:
    """A binding left in a caption, a header or a cell is put right in the script that
    emitted it, which `bind` cannot touch: `next` offers `check` for it, as for a code the
    results' contract refuses, and `bind` for a number typed in the prose (F16 of the
    Known-gaps triage)."""
    state = settled(tmp_path, findings=(
        at(tmp_path, "G2", "binding-in-table", file="results/a.json", line=None),
        at(tmp_path, "G0", "duplicate-table", file="results/a.json", line=None),
        at(tmp_path, "G2", "unquoted-result")))
    found = {(a.id, a.skill, a.argv[:1]) for a in decide(state) if a.rule != "advance"}
    assert ("provenance:binding-in-table", "results-binding", ("check",)) in found, found
    assert ("failures:duplicate-table", "results-binding", ("check",)) in found, found
    assert [argv for _id, _skill, argv in found if argv == ("bind",)], found


def test_a_code_a_skill_says_it_answers_goes_to_that_skill() -> None:
    wrong = {
        (name, code): getattr(route_of(code), "skill", None)
        for name in sorted(skill_names())
        for code in described_codes(name)
        if getattr(route_of(code), "skill", None) != name
    }
    assert wrong == {}


def test_a_route_names_a_skill_there_is_and_a_command_that_parses() -> None:
    parser = build_parser()
    for key, route in guide.ROUTES.items():
        assert route.skill is None or route.skill in skill_names(), key
        if route.argv is not None:
            parser.parse_args(list(route.argv))


def test_what_a_contract_refuses_is_not_sent_to_bind(tmp_path: Path) -> None:
    """Round 2: `duplicate-` sent a key the ledger and attested.yaml both define, and the
    results' own duplicates, to `bind`, which does nothing for either."""
    state = settled(tmp_path, findings=(
        at(tmp_path, "G0", "duplicate-key", file="literature/attested.yaml", line=None),
        at(tmp_path, "G0", "duplicate-key", file="results/a.json", line=None),
        at(tmp_path, "G0", "no-display", file="literature/ledger.yaml", line=None),
        at(tmp_path, "G0", "duplicate-table", file="results/a.json", line=None)))
    found = {(a.id, a.skill, a.argv) for a in decide(state) if a.rule != "advance"}
    assert found == {
        ("cannot-check:duplicate-key:literature-verify", "literature-verify", ("check",)),
        ("cannot-check:duplicate-key", "results-binding", ("check",)),
        ("failures:no-display:literature-verify", "literature-verify", ("check",)),
        ("failures:duplicate-table", "results-binding", ("check",)),
    }
    # Each code a prefix caught by accident, routed where the work is done.
    assert {code: (route_of(code).skill, route_of(code).argv) for code in (
        "duplicate-step", "duplicate-model", "variable-declared-twice", "bound-dangling",
        "bound-duplicated", "bound-uncheckable", "front-matter-unreadable",
        "front-matter-abstract", "reference-uncited", "reference-duplicate",
        "reference-title-duplicate")} == {
        "duplicate-step": ("results-binding", ("check",)),
        "duplicate-model": ("results-binding", ("check",)),
        "variable-declared-twice": ("results-binding", ("check",)),
        "bound-dangling": ("results-binding", ("check",)),
        "bound-duplicated": ("results-binding", ("check",)),
        "bound-uncheckable": ("results-binding", ("check",)),
        "front-matter-unreadable": ("project-setup", ("check",)),
        "front-matter-abstract": ("manuscript-writing", None),
        "reference-uncited": ("literature-verify", None),
        "reference-duplicate": ("literature-verify", None),
        "reference-title-duplicate": ("literature-verify", None),
    }  # fmt: skip


def _cited_only_in_the_sentence(root: Path) -> None:
    """An entry the manuscript cites in words alone, which G7 does not read as a citation,
    in a list that prints every entry (`nocite: '@*'`), where it is a warning of its own."""
    bib = root / "literature" / "references.bib"
    bib.write_text(bib.read_text(encoding="utf-8") + "\n@article{imaginary2018,\n"
                   "  author = {Imaginary, Anne}, title = {T}, journal = {J}, year = {2018},\n}\n",
                   encoding="utf-8")  # fmt: skip
    main = root / "manuscript" / "main.md"
    text = main.read_text(encoding="utf-8").replace("---\n", "---\nnocite: '@*'\n", 1)
    main.write_text(text + "\nImaginary (2018) showed this.\n", encoding="utf-8")


def test_next_does_not_send_a_work_cited_in_words_to_sync_bib(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """`sync-bib` would drop the entry of a work the text cites in words, so `next` offers
    no command for this warning. What it says instead is the finding's hint, in the text
    and in the JSON, with no `run:` line left empty."""
    _cited_only_in_the_sentence(project)
    assert main(["next", "--all", "--json", str(project)]) == 0
    said = json.loads(capsys.readouterr().out)
    (action,) = [one for one in said["actions"] if "reference-uncited" in one["codes"]]
    assert action["skill"] == "literature-verify", action
    assert "sync-bib" not in (action["command"] or "") and action["argv"] != ["sync-bib"], action
    assert 'cite this work in words, as in "Smith (2020) showed"' in action["why"], action
    assert "with its key, @imaginary2018" in action["why"], action
    assert "If the work really is not cited" in action["why"], action
    assert "do not use `sync-bib` for this" in action["why"], action
    assert "manuscript-guard sync-bib" not in action["why"], action

    assert main(["next", "--all", str(project)]) == 0
    text = capsys.readouterr().out
    assert "manuscript-guard sync-bib" not in text, text
    assert not re.search(r"^\s*run:\s*$", text, re.MULTILINE), text
    assert "reference-uncited" in text and "If the work really is not cited" in text, text


def test_a_warning_with_a_command_beside_this_one_keeps_it(tmp_path: Path) -> None:
    """Only `reference-uncited` loses its command: alone it is offered none, `sync-sources`,
    on the same skill, keeps its own, and the two together are told to read `check`, as any
    two commands are."""

    def action_of(*codes: str) -> guide.Action:
        state = settled(tmp_path, findings=tuple(
            at(tmp_path, "G7", code, WARN, "literature/references.bib") for code in codes))
        (action,) = [one for one in decide(state) if set(codes) <= set(one.codes)]
        return action

    assert route_of("reference-uncited").argv is None
    assert action_of("reference-uncited").argv is None
    assert "sync-sources" in action_of("literature-source-not-here").argv
    together = action_of("reference-uncited", "literature-source-not-here").argv
    assert "check" in together and "sync-bib" not in together, together


def test_a_round_with_disagreements_or_stale_answers_is_the_authors(tmp_path: Path) -> None:
    def who(checker: Checker) -> str:
        state = settled(tmp_path, stage="internal-review", checker=checker)
        return next(a for a in decide(state) if a.rule == "co-author-checks").who

    assert (who(Checker(10, 2, 0, 0)), who(Checker(10, 0, 1, 0)), who(Checker(10, 0, 0, 1))
            ) == ("agent", "author", "author")  # fmt: skip


def test_the_longest_prefix_wins() -> None:
    assert route_of("journal-style-changed").argv == ("style",)
    assert route_of("journal-profile-stale").argv == ("journal",)
    assert route_of("model-artefact").skill == "manuscript-writing"
    assert route_of("model-few-events").skill == "methods-writer"


# ------------------------------------------------------------------------- on the example

VALIDATOR = Draft202012Validator(load_schema("next"))


def tree_bytes(root: Path) -> dict[str, tuple]:
    """Every path under `root`, folders included, with its size, its time of change and, for a
    file, its bytes: a folder added or a file rewritten with the same bytes is seen too."""
    found = {}
    for path in sorted([root, *root.rglob("*")]):
        held = path.stat()
        found[path.relative_to(root).as_posix()] = (
            path.is_dir(), held.st_size, held.st_mtime_ns,
            None if path.is_dir() else path.read_bytes())
    return found


def test_next_on_the_example_writes_nothing_and_its_json_is_the_schemas(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    before = tree_bytes(project)
    assert main(["next", str(project), "--json"]) == 0
    said = json.loads(capsys.readouterr().out)
    assert main(["next", str(project), "--all"]) == 0
    text = capsys.readouterr().out
    assert tree_bytes(project) == before
    assert sorted(VALIDATOR.iter_errors(said), key=str) == []
    assert said["project"] == {"kind": "project", "format": "markdown", "error": None}
    assert said["stage"]["current"] == "drafting" and said["stage"]["next"] == "internal-review"
    assert said["counts"]["fail"] == 0 and said["checker"] is None
    rules_said = [action["rule"] for action in said["actions"]]
    assert "advance" in rules_said and "optional" not in rules_said
    for action in said["actions"]:
        assert action["title"] in text
    parser = build_parser()
    for action in said["actions"]:
        words = [action["argv"]] if action["argv"] else []
        words += [option["argv"] for option in (action["choice"] or {}).get("options", ())]
        for argv in words:
            parser.parse_args(_filled(tuple(argv)))


@pytest.mark.parametrize("asked", [[], ["--stage", "internal-review"], ["--submission"]])
def test_check_next_says_what_both_commands_say_from_one_run_of_the_gates(
    project: Path, asked: list[str], capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """The desktop app ran both, and waited for every gate twice (its design of 0.1)."""
    from manuscript_guard import running

    main_text = project / "manuscript" / "main.md"
    main_text.write_text(main_text.read_text(encoding="utf-8") + "\nA stray 7.31.\n",
                         encoding="utf-8")  # fmt: skip
    as_next = ["--stage", "submission"] if asked == ["--submission"] else asked

    def printed(*line: str) -> tuple[int, dict]:
        code = main([line[0], str(project), *line[1:], "--json"])
        return code, json.loads(capsys.readouterr().out)

    code, checked = printed("check", *asked)
    _, decided = printed("next", *as_next)
    runs: list[Path] = []
    run = running.gate_run
    monkeypatch.setattr(running, "gate_run",
                        lambda start, **how: runs.append(start) or run(start, **how))
    both_code, both = printed("check", *asked, "--next")
    assert both.pop("next") == decided and decided["actions"]
    assert both == checked and "next" not in checked
    assert both_code == code == 1 and len(runs) == 1


def test_check_next_prints_the_step_after_the_report(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["check", str(project)])
    report = capsys.readouterr().out
    main(["next", str(project)])
    decision = capsys.readouterr().out
    assert main(["check", str(project), "--next"]) == 0
    both = capsys.readouterr().out
    assert both.startswith(report.rstrip("\n"))
    step = both[len(report.rstrip("\n")):].strip("\n")
    # What `next` prints, less the lines that say again where the project stands.
    assert step.startswith("What to do now")
    first = decision[decision.index("\n1. "):].strip("\n")
    assert step.endswith(first) and "failing" not in step.splitlines()[0]


def test_check_next_says_that_the_step_is_for_another_stage_than_the_paper_s(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    said = "(decided as at internal-review; paper.yaml says drafting)"
    main(["next", str(project), "--stage", "internal-review"])
    assert said in capsys.readouterr().out
    main(["check", str(project), "--next", "--stage", "internal-review"])
    assert said in capsys.readouterr().out
    main(["check", str(project), "--next"])
    assert "paper.yaml says" not in capsys.readouterr().out


def test_check_next_reads_the_project_around_a_folder_that_is_not_there(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """As `check` does without it, so that the step is of the findings above it. `next` alone
    says the folder is missing (Known gaps)."""
    absent = str(project / "papre")
    main(["next", absent, "--json"])
    assert json.loads(capsys.readouterr().out)["project"]["kind"] == "missing"
    main(["check", absent, "--next", "--json"])
    assert json.loads(capsys.readouterr().out)["next"]["project"]["kind"] == "project"


def test_check_next_says_nothing_of_a_step_where_the_settings_cannot_be_read(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """As `check` alone: the reason on standard error, and exit 2. `next` still answers there."""
    (tmp_path / "paper.yaml").write_text("stage: [unclosed\n", encoding="utf-8")
    assert main(["check", str(tmp_path), "--next", "--json"]) == 2
    said = capsys.readouterr()
    assert said.out == "" and "paper.yaml" in said.err


@pytest.mark.parametrize("kind", ["none", "authors-only", "unreadable"])
def test_what_is_said_where_there_is_no_project_is_the_schemas(
    tmp_path: Path, kind: str, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "paper.docx").write_bytes(b"")
    if kind == "authors-only":
        (tmp_path / "authors.yaml").write_text("authors: []\n", encoding="utf-8")
    if kind == "unreadable":
        (tmp_path / "paper.yaml").write_text("stage: [unclosed\n", encoding="utf-8")
    before = tree_bytes(tmp_path)
    assert main(["next", str(tmp_path), "--json"]) == 0
    said = json.loads(capsys.readouterr().out)
    assert tree_bytes(tmp_path) == before
    assert sorted(VALIDATOR.iter_errors(said), key=str) == []
    assert said["project"]["kind"] == kind
    assert [action["rule"] for action in said["actions"]] == (
        ["cannot-check"] if kind == "unreadable" else ["start"])


def _paper(root: Path, old: str, new: str) -> None:
    path = root / "paper.yaml"
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def test_edited_results_lead_to_tier_2(project: Path) -> None:
    fragment = next((project / "results").glob("*.json"))
    document = json.loads(fragment.read_text(encoding="utf-8"))
    document["values"]["ror.point"]["display"] = "9.99"
    fragment.write_text(json.dumps(document, indent=2), encoding="utf-8")
    actions = decide(guide.inspect(project))
    assert actions[0].rule == "stale-results" and actions[0].tier == 2
    assert "results-edited" in actions[0].codes
    assert "advance" not in rules(actions)


def test_a_removed_english_gives_the_english_choice(project: Path) -> None:
    _paper(project, "english_variant: en-GB\n", "")
    action = next(a for a in decide(guide.inspect(project)) if a.rule == "choose-english")
    assert action.choice.recommended == "en-GB"
    assert "english-variant-undeclared" in action.codes


def test_a_design_set_to_other_is_settled_and_asks_the_plan_for_the_seven(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """`set study_type other` is taken, `next` no longer asks for the design, and the gates
    read the paper as one that names none: the plan is asked for the seven sections only,
    and no guideline is said to be missing for the design."""
    from manuscript_guard.contracts import load_project
    from manuscript_guard.running import run_all

    asked = [a for a in decide(guide.inspect(project)) if a.rule == "choose-study-type"]
    assert asked
    assert main(["set", "study_type", "other", "--path", str(project)]) == 0
    capsys.readouterr()
    assert main(["next", str(project), "--json"]) == 0
    said = json.loads(capsys.readouterr().out)
    assert sorted(VALIDATOR.iter_errors(said), key=str) == []
    assert "choose-study-type" not in [action["rule"] for action in said["actions"]]
    loaded, report = load_project(project)
    assert report.ok, report.render()
    assert loaded.study_type == "other"
    codes = {f.code for f in run_all(project, stage="drafting")[0].findings}
    assert not codes & {"plan-section-missing", "plan-section-empty",
                        "reporting-guideline-for-design", "schema-violation"}  # fmt: skip


def test_a_deleted_profile_gives_the_journal_choice(project: Path) -> None:
    (project / "profiles" / "journals" / "demo-journal.yaml").unlink()
    action = next(a for a in decide(guide.inspect(project)) if a.rule == "choose-journal")
    assert action.choice.recommended == "profile"
    assert action.codes == ("journal-profile-missing",)


def test_an_emptied_guideline_gives_the_checklist_choice(project: Path) -> None:
    _paper(project, "reporting_guideline:\n  - DEMO-OBS\n", "reporting_guideline: []\n")
    state = guide.inspect(project)
    assert state.reporting_guidelines == ()
    action = next(a for a in decide(state) if a.rule == "choose-guideline")
    assert action.choice.options[-1].id == "other"


def test_an_open_round_of_checks_is_read_and_left_as_it_was(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    record = project / "checks" / "decisions.csv"
    record.parent.mkdir()
    record.write_text("when,by,id,group,title,status,note,digest,bundle\n"
                      "2026-10-28,Ada,gone,values,Gone,ok,,,\n", encoding="utf-8")  # fmt: skip
    before = tree_bytes(project)
    state = guide.inspect(project, stage="internal-review")
    assert capsys.readouterr() == ("", "")
    assert tree_bytes(project) == before
    assert state.checker is not None and state.checker.items > 0
    assert state.checker.outstanding == state.checker.items
    said = to_dict(state, decide(state))
    assert sorted(VALIDATOR.iter_errors(said), key=str) == []
    assert said["checker"]["outstanding"] == state.checker.items
    assert "co-author-checks" in [action["rule"] for action in said["actions"]]


def test_latex_shows_no_round_of_checks_nor_page_nor_proof(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A known gap (DESIGN.md, Known gaps, "`next` shows no co-author checker for a LaTeX
    manuscript"): a round begun is not read and a note says why, and with nothing failing at
    submission neither the page nor the proof check is offered."""
    from manuscript_guard.guide.model import LATEX_CHECKER

    root = tmp_path / "tex"
    assert main(["init", str(root), "--latex"]) == 0
    capsys.readouterr()
    for folder in (root, project):
        (folder / "checks").mkdir()
        (folder / "checks" / "decisions.csv").write_text(
            "when,by,id,group,title,status,note,digest,bundle\n"
            "2026-10-28,Ada,gone,values,Gone,ok,,,\n", encoding="utf-8")  # fmt: skip
    latex = guide.inspect(root, stage="internal-review")
    assert latex.format == "latex" and latex.checker is None
    assert LATEX_CHECKER in latex.notes
    # The other side: the same round begun on a Markdown manuscript is read.
    markdown = guide.inspect(project, stage="internal-review")
    assert markdown.checker is not None and LATEX_CHECKER not in markdown.notes
    for fmt, offered in (("latex", False), ("markdown", True)):
        ids = {a.id for a in decide(settled(tmp_path, stage="submission", format=fmt))}
        assert ("optional:checker" in ids) is offered and ("optional:proof" in ids) is offered


def test_a_path_that_is_not_there_is_said_and_nothing_offered(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "paper.docx").write_bytes(b"")
    assert main(["next", str(tmp_path / "papr"), "--json"]) == 0
    said = json.loads(capsys.readouterr().out)
    assert sorted(VALIDATOR.iter_errors(said), key=str) == []
    assert said["project"]["kind"] == MISSING and "does not exist" in said["project"]["error"]
    assert said["actions"] == []
    assert main(["next", str(tmp_path / "papr")]) == 0
    assert "does not exist" in capsys.readouterr().out


def test_a_repositorys_own_notes_are_no_paper(tmp_path: Path) -> None:
    for name in ("README.md", "readme.de.md", "CODE_OF_CONDUCT.md", "SECURITY.md", "NEWS.md",
                 "HISTORY.md", "TODO.md", "CONTRIBUTING.md", "AGENTS.md", "CLAUDE.md",
                 "GEMINI.md", "LICENSE.md", "Licence.md", "CHANGELOG.md", "draft.md"):
        (tmp_path / name).write_text("x", encoding="utf-8")
    assert guide.inspect(tmp_path).candidates == ("draft.md",)


@pytest.mark.parametrize("broken", ["cp1252", "authors"])
def test_what_cannot_be_read_of_a_round_is_a_note_and_next_still_decides(
    project: Path, broken: str, capsys: pytest.CaptureFixture[str]
) -> None:
    record = project / "checks" / "decisions.csv"
    record.parent.mkdir()
    header = "when,by,id,group,title,status,note,digest,bundle\n"
    if broken == "cp1252":
        record.write_bytes((header + "2026-10-28,Ren\u00e9e,x,values,Caf\u00e9,ok,,,\n")
                           .encode("cp1252"))
    else:
        record.write_text(header, encoding="utf-8")
        (project / "authors.yaml").write_text("- just a list\n", encoding="utf-8")
    assert main(["next", str(project), "--json", "--stage", "internal-review"]) == 0
    said = json.loads(capsys.readouterr().out)
    assert sorted(VALIDATOR.iter_errors(said), key=str) == []
    assert said["checker"] is None
    assert any("co-authors' checks stand could not be read" in note for note in said["notes"])


def _codes_of(root: Path, stage: str) -> set[str]:
    from manuscript_guard.running import run_all

    report, *_ = run_all(root, stage=stage)
    return {finding.code for finding in report.findings}


def test_every_code_the_gates_report_here_is_routed(
    project: Path, tmp_path: Path
) -> None:
    """What the walk of the source cannot find, the gates say when run: the example at
    submission, an empty project of each format, and the example with its results edited,
    its English, its profile and its guideline taken away."""
    seen = _codes_of(project, "submission")
    for latex in (False, True):
        root = tmp_path / f"empty-{latex}"
        assert main(["init", str(root), *(["--latex"] if latex else [])]) == 0
        seen |= _codes_of(root, "submission")
    fragment = next((project / "results").glob("*.json"))
    document = json.loads(fragment.read_text(encoding="utf-8"))
    document["values"]["ror.point"]["display"] = "9.99"
    fragment.write_text(json.dumps(document, indent=2), encoding="utf-8")
    _paper(project, "english_variant: en-GB\n", "")
    _paper(project, "reporting_guideline:\n  - DEMO-OBS\n", "reporting_guideline: []\n")
    (project / "profiles" / "journals" / "demo-journal.yaml").unlink()
    seen |= _codes_of(project, "submission")
    assert len(seen) > 20
    assert sorted(code for code in seen if not _routed(code)) == []
