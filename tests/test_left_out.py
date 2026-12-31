"""`check` and `next` for a reader who may not be shown the journal's letter, or the code.

The paper is that of `test_tools_give`: the example, with a word of its own in each kind of file.
Here it has a second round, a plan, and a script that loads a package with that word for a name.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from collections import defaultdict
from collections.abc import Iterator
from contextlib import nullcontext
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_emit_code_step import ADAPTER, edit, git, run  # noqa: E402
from test_steps import CODE_METHODS, code_study, needs_git  # noqa: E402
from test_tools_give import MODEL, WORDS, marked  # noqa: E402, F401

from manuscript_guard import left_out, running  # noqa: E402
from manuscript_guard.agent_tools.kinds import CODE, LETTER  # noqa: E402
from manuscript_guard.cli import main  # noqa: E402
from manuscript_guard.contracts import load_project  # noqa: E402
from manuscript_guard.findings import FAIL, INFO, WARN, Finding, Report  # noqa: E402
from manuscript_guard.gates import reconcile  # noqa: E402
from manuscript_guard.left_out import ABOUT_THE_FILE, READS, LeaveOut  # noqa: E402
from manuscript_guard.said import ours, say  # noqa: E402

SECOND = "Zsecondish"
NOTHING = {FAIL: 0, WARN: 0, INFO: 0}


@pytest.fixture(scope="module")
def paper(marked: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:  # noqa: F811
    root = tmp_path_factory.mktemp("left") / "paper"
    shutil.copytree(marked, root, ignore=shutil.ignore_patterns("build"))
    script = root / MODEL
    script.write_text(
        "library(Zcodish)\nsetwd('~/Zcodish')\n" + script.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    first = yaml.safe_load((root / "revision" / "round-1.yaml").read_text(encoding="utf-8"))
    point = {"id": "1", "comment": f"{SECOND}: name the 7 sites."}
    typed = {"id": "2", "comment": "Say more.", "response": f"[AUTHOR: {SECOND}] and 99."}
    _round(root, 2, {**first, "round": 2, "reviewers": [
        {"id": "reviewer-1", "points": [point, typed]}]})  # fmt: skip
    return root


def _round(root: Path, number: int, document: dict) -> None:
    (root / "revision" / f"round-{number}.yaml").write_text(
        yaml.safe_dump(document), encoding="utf-8"
    )


#: What a command said of the paper, by its words: the paper stays as it is, and one check of it
#: takes seconds.
_SAID: dict[tuple[str, ...], tuple[int, str]] = {}


def said(capsys, command: str, root: Path, *words: str) -> tuple[int, str]:
    """The exit status of a command, and all that it prints."""
    asked = (command, str(root), "--stage", "submission", *words)
    if asked not in _SAID:
        capsys.readouterr()
        code = main(list(asked))
        printed = capsys.readouterr()
        _SAID[asked] = code, printed.out + printed.err
    return _SAID[asked]


def told(capsys, root: Path, *words: str) -> dict:
    """What `check --next --json` prints, which holds what `next --json` does."""
    return json.loads(said(capsys, "check", root, "--next", "--json", *words)[1])


def without(*kinds: str) -> list[str]:
    return [word for kind in kinds for word in ("--leave-out", kind)]


def _how_many(findings: list[dict]) -> dict[str, int]:
    return {level: sum(one["severity"] == level for one in findings) for level in NOTHING}


# ------------------------------------------------------------------------------- check


def test_no_word_of_a_kind_left_out_is_in_what_check_says(paper: Path, capsys) -> None:
    code, whole = said(capsys, "check", paper, "--next", "--json")
    assert WORDS[LETTER] in whole and SECOND in whole and WORDS[CODE] in whole and code == 1
    for kinds in ([LETTER], [CODE], [LETTER, CODE]):
        code, shown = said(capsys, "check", paper, "--next", "--json", *without(*kinds))
        assert code == 1
        assert (WORDS[LETTER] in shown) == (SECOND in shown) == (LETTER not in kinds)
        assert (WORDS[CODE] in shown) == (CODE not in kinds)


def test_what_fails_still_fails_and_is_counted(paper: Path, capsys) -> None:
    """Each finding is shown as it is in the whole report, or counted under its kind."""
    whole, part = told(capsys, paper), told(capsys, paper, *without(LETTER, CODE))
    kept = [one["key"] for one in part["findings"]]
    gone = [one for one in whole["findings"] if one["key"] not in kept]
    assert [one for one in whole["findings"] if one["key"] in kept] == part["findings"]
    left = part["left_out"]
    assert set(left) == {LETTER, CODE} and all(sum(of.values()) for of in left.values())
    assert {level: left[LETTER][level] + left[CODE][level] for level in NOTHING} == _how_many(gone)
    assert "left_out" not in whole
    for name in ("ok", "stage", "counts", "assurance"):
        assert part[name] == whole[name]


def test_the_text_says_how_many_were_left_out_and_counts_them(paper: Path, capsys) -> None:
    whole = told(capsys, paper)
    code, part = said(capsys, "check", paper, *without(LETTER, CODE))
    left = told(capsys, paper, *without(LETTER, CODE))["left_out"]
    for word in (WORDS[LETTER], SECOND, WORDS[CODE]):
        assert word not in part
    levels = _how_many(whole["findings"])
    assert code == 1 and f"\n{levels[FAIL]} failing, {levels[WARN]} warning" in part
    assert f"{sum(left[LETTER].values())} that quote the journal's letter" in part
    assert f"{sum(left[CODE].values())} that quote" in part


def test_a_round_that_may_be_shown_is(paper: Path, capsys) -> None:
    part = said(capsys, "check", paper, *without(LETTER), "--keep-round", "1")[1]
    assert WORDS[LETTER] in part and SECOND not in part
    part = said(capsys, "check", paper, *without(LETTER), "--keep-round", "2")[1]
    assert WORDS[LETTER] not in part and SECOND in part
    part = told(capsys, paper, *without(LETTER), "--keep-round", "1", "--keep-round", "2")
    assert part["left_out"] == {LETTER: NOTHING}


@pytest.mark.parametrize("command", ["check", "next"])
def test_a_round_is_kept_only_from_the_letter_left_out(paper: Path, capsys, command) -> None:
    code, shown = said(capsys, command, paper, *without(CODE), "--keep-round", "1")
    assert code == 2 and "--leave-out letter" in shown


def test_what_is_said_of_a_file_and_not_of_its_words_stays(paper: Path, capsys) -> None:
    """That a script names a path is no line of it."""
    shown = {one["code"] for one in told(capsys, paper, *without(LETTER, CODE))["findings"]}
    assert {"submitted-copy-altered", "absolute-path-in-script"} <= shown
    assert "methods-drift" in shown  # At methods.lock, which is no script.
    assert not {"plan-package-unnamed", "figure-source-text-number", "point-unanswered",
                "reply-unbound-number"} & shown  # fmt: skip


@needs_git
def test_a_step_s_code_is_named_by_its_file_and_not_by_its_function(tmp_path, capsys) -> None:
    """What `em.code_step` marks is a function of a script: its name is a word of it."""
    anchor = " {{method.model.stacked}}"
    root = code_study(tmp_path, CODE_METHODS.replace(anchor, ""))
    main_text = root / "manuscript" / "main.md"
    reconcile(load_project(root)[0])
    main_text.write_text(CODE_METHODS, encoding="utf-8")

    def holds(code: str) -> None:
        for words in (["check", "--next", "--json"], ["check"], ["next", "--json"]):
            shown = []
            for leaves in ([], without(CODE)):
                main([words[0], str(root), "--stage", "submission", *words[1:], *leaves])
                shown.append(capsys.readouterr().out)
            whole, part = shown
            assert "fit_stacked" not in part
            assert "--json" not in words or (code in whole and code in part)
            if words[0] == "check":
                assert "code/analysis.py:8-11 (fit_stacked at results-" in whole
                assert "code/analysis.py:8-11 (at results-" in part

    holds("method-pair-unread")
    reconcile(load_project(root)[0])
    said = main_text.read_text(encoding="utf-8")
    main_text.write_text(said.replace("every row alike", "each row alike"), encoding="utf-8")
    holds("method-claim-changed")
    reconcile(load_project(root)[0])
    edit(root, "return sum(r * x", "return max(r * x")
    git(root, "commit", "-qam", "the second run")
    git(root, "tag", "results-v2")
    run(root, ADAPTER.replace("results-v1", "results-v2"))
    holds("method-step-changed")


@pytest.fixture
def small(tmp_path: Path) -> Path:
    """A paper of one line, with no round and no script."""
    (tmp_path / "manuscript").mkdir()
    (tmp_path / "manuscript" / "main.md").write_text("Seen in 77 adults.\n", encoding="utf-8")
    (tmp_path / "paper.yaml").write_text("schema: paper/v1\ntitle: A paper\n", encoding="utf-8")
    return tmp_path


def test_a_paper_with_neither_has_nothing_left_out(small: Path, capsys) -> None:
    whole, part = told(capsys, small), told(capsys, small, *without(LETTER, CODE))
    assert part.pop("left_out") == part["next"].pop("left_out") == {LETTER: NOTHING, CODE: NOTHING}
    assert part == whole
    assert "nothing. No finding quotes" in said(capsys, "check", small, *without(CODE))[1]


# --------------------------------------------------------------- a gate that could not run


def test_a_round_that_cannot_be_read_is_not_quoted(small: Path, capsys) -> None:
    """The error of a file that is no YAML shows the line it stopped at."""
    (small / "revision").mkdir()
    (small / "revision" / "round-2.yaml").write_text(
        f"reviewers:\n  - {SECOND}: [\n    {SECOND} : : }}\n", encoding="utf-8"
    )
    assert SECOND in said(capsys, "check", small, *without(CODE))[1]
    part = told(capsys, small, *without(LETTER), "--keep-round", "1")
    assert SECOND not in json.dumps(part) and part["left_out"][LETTER][FAIL] and not part["ok"]
    assert "gate-errored" not in [one["code"] for one in part["findings"]]
    assert "gate-errored" in [code for one in part["next"]["actions"] for code in one["codes"]]


def test_an_error_of_a_gate_that_reads_the_scripts_is_not_said(
    small: Path, capsys, monkeypatch
) -> None:
    def stops(*_args, **_named):
        raise ValueError(f"no such name: {WORDS[CODE]}")

    monkeypatch.setattr(running, "check_software", stops)
    shown = "G12 could not run: ValueError: no such name"
    assert shown in said(capsys, "check", small, *without(LETTER))[1]
    part = said(capsys, "check", small, *without(CODE))[1]
    assert shown not in part and WORDS[CODE] not in part


class _Opened:
    """What each gate opens of a paper: a script, or a file of a round."""

    def __init__(self) -> None:
        self.gate: str | None = None
        self.kinds: dict[str, set[str]] = defaultdict(set)
        self.root = ""

    def __call__(self, event: str, args: tuple) -> None:
        if self.gate is None or event != "open" or not isinstance(args[0], (str, os.PathLike)):
            return
        name = os.fspath(args[0])
        name = name.replace("\\", "/") if isinstance(name, str) else ""
        if name.startswith(f"{self.root}/revision/"):
            self.kinds[LETTER].add(self.gate)
        elif name.startswith(self.root) and name.lower().endswith((".py", ".r")):
            self.kinds[CODE].add(self.gate)


#: One for the run: a hook Python is given cannot be taken back, and this one is off between tests.
_OPENED = _Opened()


@pytest.fixture
def opened(monkeypatch, paper: Path) -> Iterator[_Opened]:
    if not getattr(_OPENED, "on", False):
        sys.addaudithook(_OPENED)
        _OPENED.on = True
    guarded = running.guarded

    def watched(name: str, *args):
        _OPENED.gate = name
        try:
            return guarded(name, *args)
        finally:
            _OPENED.gate = None

    monkeypatch.setattr(running, "guarded", watched)
    # What one gate read is kept for the next, which would then open nothing.
    monkeypatch.setattr(running, "digests_once", nullcontext)
    monkeypatch.setattr(running, "texts_once", nullcontext)
    _OPENED.kinds.clear()
    _OPENED.root = paper.as_posix()
    yield _OPENED
    _OPENED.gate = None


def test_the_gates_that_read_a_round_or_a_script_are_the_ones_named(
    paper: Path, opened: _Opened
) -> None:
    """A gate that could not run says why, and that can quote what it was reading. A gate that
    comes to read a script, or a round, has to be added to `READS`."""
    running.run_all(paper, stage="submission")
    assert dict(opened.kinds) == {kind: set(gates) for kind, gates in READS.items()}


# ------------------------------------------------------------------------ by where it stands


def finding(gate: str, code: str, path: str | None = None, message: str = "Said") -> Finding:
    return Finding(gate, code, message, path=None if path is None else Path("/paper") / path)


def leaving(*kinds: str, rounds=(1, 2), kept=()) -> LeaveOut:
    return LeaveOut(Path("/paper"), frozenset(kinds), frozenset(rounds), frozenset(kept))


@pytest.mark.parametrize(
    ("one", "of"),
    [
        (finding("G3", "a-code-nobody-listed", "figures/forest.R"), CODE),
        (finding("G16", "a-code-nobody-listed", "analysis/lib/Model.SAS"), CODE),
        (finding("G1", "script-newer", "analysis/model.R"), None),
        (finding("G1", "input-changed", "results/01.json"), None),
        (finding("G2", "unclassified-number", "manuscript/main.md"), None),
        (finding("G13", "a-code-nobody-listed"), LETTER),
        (finding("G2", "a-code-nobody-listed", "revision/letter.md"), LETTER),
        (finding("G13", "submitted-copy-altered", "revision/round-1/submitted/main.md"), None),
        (finding("G7", "gate-errored"), None),
        (finding("G4", "gate-errored"), LETTER),
    ],
)
def test_a_finding_is_left_out_by_where_its_words_come_from(one: Finding, of) -> None:
    assert leaving(LETTER, CODE).kind(one) == of
    assert leaving(*({LETTER, CODE} - {of})).kind(one) is None


def test_the_round_is_the_file_s_or_the_one_the_sentence_names() -> None:
    point = say("round {round}, {reviewer} point {point}", round=2, reviewer="round 1", point="1")
    asked = say("{point} has no response", point=point)
    deferred = say("{said}  [not due until {due}]", said=ours(asked), due="submission")
    for one in (finding("G13", "x", message=asked), finding("G13", "x", message=deferred),
                finding("G2", "x", "revision/round-2.yaml"),
                finding("G13", "x", "revision/round-2/submitted/main.md")):  # fmt: skip
        assert leaving(LETTER, kept=[2]).kind(one) is None
        assert leaving(LETTER, kept=[1]).kind(one) == LETTER


@pytest.mark.parametrize("one", [
    finding("G13", "x"), finding("G13", "x", message="round 1 is said and not given"),
    finding("G2", "x", "revision/letter.md"), finding("G2", "x", "revision/round-x.yaml"),
    finding("G2", "gate-errored"), finding("G13", "gate-errored"),
])  # fmt: skip
def test_where_no_round_is_told_every_round_must_be_kept(one: Finding) -> None:
    assert leaving(LETTER, kept=[1]).kind(one) == LETTER
    assert leaving(LETTER, kept=[1, 2]).kind(one) is None


def test_a_paper_with_no_round_has_no_letter_to_leave_out() -> None:
    assert leaving(LETTER, rounds=()).kind(finding("G2", "gate-errored")) is None


def test_what_says_nothing_of_the_words_is_a_code_the_package_reports() -> None:
    codes = Path(left_out.__file__).with_name("data") / "finding_codes.json"
    assert set(json.loads(codes.read_text(encoding="utf-8"))["codes"]) >= ABOUT_THE_FILE


# -------------------------------------------------------------------------------- next


def test_next_decides_on_all_of_it_and_quotes_none(paper: Path, capsys) -> None:
    whole = told(capsys, paper)["next"]
    both = told(capsys, paper, *without(LETTER, CODE))
    part = both["next"]
    assert part["left_out"] == both["left_out"] and "left_out" not in whole
    assert part["counts"] == whole["counts"]
    for name in ("id", "title", "count", "codes", "command", "who"):
        assert [one[name] for one in part["actions"]] == [one[name] for one in whole["actions"]]
    assert SECOND in json.dumps(whole)


def test_next_alone_says_it_too(paper: Path, capsys) -> None:
    code, shown = said(capsys, "next", paper, "--all", *without(LETTER, CODE))
    for word in (WORDS[LETTER], SECOND, WORDS[CODE]):
        assert word not in shown
    assert code == 0 and "Left out, as asked" in shown and "not shown: it quotes" in shown


@pytest.mark.parametrize("command", ["check", "next"])
def test_a_front_end_gives_a_round_by_its_number(command: str) -> None:
    """`serve` takes a whole number for each, and a round of 0 is none."""
    from manuscript_guard.cli import build_parser
    from manuscript_guard.serve.arguments import schema_of

    [commands] = build_parser()._subparsers._group_actions
    asked = schema_of(commands.choices[command])["properties"]
    assert asked["keep_round"]["items"] == {"type": "integer", "minimum": 1}
    assert asked["leave_out"]["items"] == {"type": "string", "enum": [LETTER, CODE]}
    with pytest.raises(SystemExit):
        build_parser().parse_args([command, "--leave-out", "letter", "--keep-round", "0"])


def test_next_where_there_is_no_paper_leaves_nothing_out(tmp_path: Path, capsys) -> None:
    code, shown = said(capsys, "next", tmp_path / "gone", "--json", *without(LETTER))
    assert code == 0 and "left_out" not in json.loads(shown)


# --------------------------------------------------------------------------- the report alone


def test_a_report_that_left_all_of_it_out_does_not_read_as_clean() -> None:
    report = Report((finding("G13", "x"), finding("G3", "x", "figures/forest.py")))
    asked = leaving(LETTER, CODE)
    part = json.loads(report.to_json(left_out=asked))
    assert part["findings"] == [] and part["ok"] is False
    assert part["left_out"] == {LETTER: {**NOTHING, FAIL: 1}, CODE: {**NOTHING, FAIL: 1}}
    assert "2 findings" in asked.said(report.findings)
