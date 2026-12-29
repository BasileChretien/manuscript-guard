"""The suite run in parts: `--part K/N` (tests/conftest.py) and CI's test jobs, which are parts.

A part that held no test, or a test that stood in no part, would pass having tested less
than the whole suite, and nothing would say so. These hold that the parts of a run are the
run, each test once, and that CI asks for every part on each system it tests.
"""

from __future__ import annotations

import copy
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from conftest import PART, part_of, part_wanted

REPO = Path(__file__).resolve().parent.parent
CI = REPO / ".github" / "workflows" / "ci.yml"

#: A collection is a second or two; a machine running other suites takes many times that.
COLLECTED_WITHIN = 300


def collected(*options: str) -> list[str]:
    """The tests pytest would run of this file and one other, under these options."""
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider",
         "tests/test_parts.py", "tests/test_version.py", *options],
        cwd=REPO, capture_output=True, text=True, timeout=COLLECTED_WITHIN,
    )  # fmt: skip
    assert done.returncode == 0, done.stdout + done.stderr
    return [line for line in done.stdout.splitlines() if "::" in line]


def test_the_parts_of_a_run_are_the_run_and_hold_each_test_once() -> None:
    whole = collected()
    assert len(whole) > 6, whole
    parts = [collected(PART, f"{part}/3") for part in (1, 2, 3)]
    assert all(parts), "a part of these files holds no test: choose others for this test"
    assert sorted(test for part in parts for test in part) == sorted(whole)
    assert sum(map(len, parts)) == len(set(whole))


def test_one_part_of_one_is_the_whole_run() -> None:
    assert collected(PART, "1/1") == collected()


@pytest.mark.parametrize("name", ["tests/test_a.py::test_b", "tests/test_a.py::test_b[é-1]", ""])
@pytest.mark.parametrize("parts", [1, 2, 4, 7])
def test_a_test_stands_in_one_part_and_always_the_same(name: str, parts: int) -> None:
    assert part_of(name, parts) in range(1, parts + 1)
    assert part_of(name, parts) == part_of(name, parts)


def test_a_test_s_part_is_the_same_in_another_process() -> None:
    """Each part is another runner, and each parallel worker another process: `hash` would
    put a test in one part here and another there, and in none of the four on some run."""
    name = "tests/test_corruption.py::test_a_typed_software_version_fails"
    other = subprocess.run(
        [sys.executable, "-c",
         f"import sys; sys.path.insert(0, 'tests'); import conftest; "
         f"print(conftest.part_of({name!r}, 4))"],
        cwd=REPO, capture_output=True, text=True, timeout=COLLECTED_WITHIN,
    )  # fmt: skip
    assert other.returncode == 0, other.stderr
    assert int(other.stdout) == part_of(name, 4)


def test_many_tests_fall_into_parts_of_about_one_size() -> None:
    names = [f"tests/test_{file}.py::test_{test}" for file in range(40) for test in range(100)]
    sizes = [sum(part_of(name, 4) == part for name in names) for part in (1, 2, 3, 4)]
    assert sum(sizes) == len(names)
    assert min(sizes) > 0.9 * len(names) / 4, sizes


@pytest.mark.parametrize("text", ["", "2", "0/4", "5/4", "2/0", "a/4", "2/4/8", "-1/4", "1.0/4"])
def test_a_part_that_is_not_one_of_several_is_refused(text: str) -> None:
    with pytest.raises(pytest.UsageError, match="not a part K of N"):
        part_wanted(text)


def test_a_part_is_read_as_written() -> None:
    assert part_wanted("2/4") == (2, 4)
    assert part_wanted(" 4/4 ") == (4, 4)


def test_a_part_that_cannot_be_read_stops_the_run() -> None:
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider",
         "tests/test_version.py", PART, "5/4"],
        cwd=REPO, capture_output=True, text=True, timeout=COLLECTED_WITHIN,
    )  # fmt: skip
    assert done.returncode != 0
    assert "not a part K of N" in done.stdout + done.stderr


#: The operating systems and Pythons the suite runs on, each once in a run of CI on main. One
#: taken away or added is a decision, and is made here too.
SYSTEMS = {
    ("ubuntu-latest", "3.10"),
    ("ubuntu-latest", "3.13"),
    ("ubuntu-latest", "3.14"),
    ("windows-latest", "3.10"),
    ("windows-latest", "3.13"),
    ("macos-latest", "3.10"),
    ("macos-latest", "3.13"),
}
#: Those a pull request does not wait for, which main alone runs.
MAIN_ALONE = {("macos-latest", "3.10")}
#: The two steps that are the suite: on parallel workers, then the tests that read a clock.
#: Each step is its command, word for word, and nothing more, so that nothing added to one
#: (`-k`, `--deselect`, `|| true`, an `env`, a `shell`) leaves a test out or lets one fail
#: unseen.
THIS_PART = PART + " ${{ matrix.part }}/${{ matrix.parts }}"
SUITE = [
    f'pytest -q -rs -n auto -m "not timing" {THIS_PART} --durations=50 --durations-min=2',
    f"pytest -q -rs -m timing {THIS_PART} --durations=50 --durations-min=2",
]
#: What a merge waits for by its name, so each part has one of its own.
NAMED = (
    "test (${{ matrix.system.os }}, ${{ matrix.system.python }},"
    " part ${{ matrix.part }} of ${{ matrix.parts }})"
)
LINT = "ruff check src tests"
#: What each job's environment requires, so that a tool that is not there stops the run where
#: its tests would skip: the workflow's own, and the job's (tests/conftest.py).
REQUIRED = {"MANUSCRIPT_GUARD_REQUIRE_PANDOC"}, {"MANUSCRIPT_GUARD_REQUIRE_POPPLER"}
NOT_A_DRAFT = "github.event_name != 'pull_request' || github.event.pull_request.draft == false"
ON_MAIN = "github.event_name != 'pull_request'"


def suite_steps(job: dict) -> list[dict]:
    """The steps of a job that run pytest over the whole suite, or a part of it: those that
    name no test file."""
    runs = [step for step in job["steps"] if re.search(r"\bpytest\b", step.get("run", ""))]
    return [step for step in runs if PART in step["run"] or "tests/test_" not in step["run"]]


def held(workflow: dict) -> None:
    """CI runs every part of the suite, once, on each of `SYSTEMS`, and says which it ran: all
    of them on main, and all but `MAIN_ALONE` on a pull request.

    A matrix with an `exclude` or an `include` is refused, whatever it takes out or puts in:
    with neither, the jobs are each system with each part, which is what is read here. The
    macOS jobs alone wait, and for `first` alone (Basile, 2026-12-28)."""
    on_main, on_a_pull_request = [], []
    assert set(workflow["env"]) == REQUIRED[0] and all(workflow["env"].values())
    assert "defaults" not in workflow, "a shell for every step may pass over a failure"
    assert "PYTEST_ADDOPTS" not in str(workflow), "options no step here shows"
    for name, job in workflow["jobs"].items():
        steps = suite_steps(job)
        if not steps:
            continue
        assert steps == [{"run": command} for command in SUITE], name
        assert {"run": LINT} in job["steps"], f"{name}: no lint"
        required = job.get("env", {})
        assert set(required) == REQUIRED[1] and all(required.values()), f"{name}: {required}"
        assert "defaults" not in job, f"{name}: a shell may pass over a failure"
        for part in (job, *job["steps"]):
            assert "continue-on-error" not in part, f"{name}: a failure would pass"
        assert job["name"] == NAMED, f"{name}: a check that does not say what it ran"
        assert job["runs-on"] == "${{ matrix.system.os }}", name
        (python,) = [s for s in job["steps"] if "actions/setup-python@" in s.get("uses", "")]
        assert python["with"]["python-version"] == "${{ matrix.system.python }}", name
        assert job["strategy"]["fail-fast"] is False, f"{name}: a failure would stop the others"
        matrix = job["strategy"]["matrix"]
        assert set(matrix) == {"system", "part", "parts"}, f"{name}: {sorted(matrix)}"
        (count,) = matrix["parts"]
        assert count > 1 and matrix["part"] == list(range(1, count + 1)), f"{name}: {matrix}"
        systems = [(system["os"], system["python"]) for system in matrix["system"]]
        on_main += systems
        if job.get("if") != ON_MAIN:
            on_a_pull_request += systems
        if any(runner.startswith("macos") for runner, _ in systems):
            assert job.get("needs") == "first" and job.get("if", ON_MAIN) == ON_MAIN, name
        else:
            assert "needs" not in job and job.get("if") == NOT_A_DRAFT, name
    once = "each system once, and none besides"
    assert sorted(on_main) == sorted(SYSTEMS), f"on main: {once}"
    assert sorted(on_a_pull_request) == sorted(SYSTEMS - MAIN_ALONE), f"on a pull request: {once}"


def test_ci_runs_every_part_of_the_suite_on_each_system() -> None:
    held(yaml.safe_load(CI.read_text(encoding="utf-8")))


def _matrix(workflow: dict, job: str) -> dict:
    return workflow["jobs"][job]["strategy"]["matrix"]


def _suite(workflow: dict, job: str, which: int) -> dict:
    return suite_steps(workflow["jobs"][job])[which]


#: Workflows that would leave tests out, run them twice or not say so: each a change of CI's.
BROKEN = {
    "a part left out": lambda w: _matrix(w, "test").update(part=[1, 2, 4]),
    "a part left out on macOS": lambda w: _matrix(w, "test-macos").update(part=[1]),
    "more parts asked for than run": lambda w: _matrix(w, "first").update(parts=[5]),
    "two numbers of parts": lambda w: _matrix(w, "test").update(parts=[4, 2]),
    "one part excluded": lambda w: _matrix(w, "test").update(exclude=[{"part": 2}]),
    "one system's part excluded": lambda w: _matrix(w, "test-macos").update(
        exclude=[{"system": {"os": "macos-latest", "python": "3.13"}, "part": 1}]
    ),
    "a part included": lambda w: _matrix(w, "first").update(include=[{"part": 1, "parts": 9}]),
    "a system left out": lambda w: _matrix(w, "test")["system"].pop(),
    "a system run twice": lambda w: _matrix(w, "test")["system"].append(
        {"os": "ubuntu-latest", "python": "3.13"}
    ),
    "a job left out": lambda w: w["jobs"].pop("test"),
    "main without macOS on 3.13": lambda w: w["jobs"].pop("test-macos"),
    "main without macOS on 3.10": lambda w: w["jobs"].pop("test-macos-main"),
    "one Python twice on macOS": lambda w: _matrix(w, "test-macos-main").update(
        system=[{"os": "macos-latest", "python": "3.13"}]
    ),
    "a pull request without macOS": lambda w: w["jobs"]["test-macos"].update({"if": ON_MAIN}),
    "a pull request that waits for both": lambda w: w["jobs"]["test-macos-main"].pop("if"),
    "macOS on another condition": lambda w: w["jobs"]["test-macos-main"].update(
        {"if": "github.event_name == 'pull_request'"}
    ),
    "a part left out on main alone": lambda w: _matrix(w, "test-macos-main").update(part=[2]),
    "a step that runs the whole suite": lambda w: _suite(w, "test", 0).update(
        run=SUITE[0].replace(f" {THIS_PART}", "")
    ),
    "a step that always runs the first part": lambda w: _suite(w, "test", 1).update(
        run=SUITE[1].replace(THIS_PART, f"{PART} 1/4")
    ),
    "a step that leaves a test out": lambda w: _suite(w, "test-macos", 0).update(
        run=SUITE[0] + " --deselect tests/test_web.py"
    ),
    "a step that may not run": lambda w: _suite(w, "test", 1).update({"if": "runner.os != 'x'"}),
    "options in a step's environment": lambda w: _suite(w, "test", 0).update(
        env={"PYTEST_ADDOPTS": "-k gates"}
    ),
    "options in a job's environment": lambda w: w["jobs"]["test"]["env"].update(
        PYTEST_ADDOPTS="-k gates"
    ),
    "options in every job's environment": lambda w: w["env"].update(PYTEST_ADDOPTS="-k gates"),
    "options an earlier step sets": lambda w: w["jobs"]["test"]["steps"].insert(
        0, {"run": 'echo "PYTEST_ADDOPTS=-k gates" >> "$GITHUB_ENV"'}
    ),
    "a shell that passes over a failure": lambda w: _suite(w, "test", 0).update(
        shell="bash -c '{0} || true'"
    ),
    "a job's shell that passes over a failure": lambda w: w["jobs"]["test"].update(
        defaults={"run": {"shell": "bash -c '{0} || true'"}}
    ),
    "every job's shell that passes over a failure": lambda w: w.update(
        defaults={"run": {"shell": "bash -c '{0} || true'"}}
    ),
    "poppler no longer required": lambda w: w["jobs"]["test-macos"].pop("env"),
    "poppler required at no version": lambda w: w["jobs"]["test"]["env"].update(
        MANUSCRIPT_GUARD_REQUIRE_POPPLER=""
    ),
    "pandoc no longer required": lambda w: w["env"].clear(),
    "a lint that cannot fail": lambda w: next(
        step for step in w["jobs"]["test"]["steps"] if step.get("run") == LINT
    ).update(run=f"{LINT} || true"),
    "no step for the timed tests": lambda w: w["jobs"]["test"]["steps"].remove(
        _suite(w, "test", 1)
    ),
    "a failure that passes": lambda w: w["jobs"]["test"].update({"continue-on-error": True}),
    "another job that runs a part": lambda w: w["jobs"]["web"]["steps"].append(
        {"run": f"pytest -q tests/test_web.py {PART} 1/4"}
    ),
    "one name for every part": lambda w: w["jobs"]["test"].update(name="test"),
    "one Python for every job": lambda w: next(
        step for step in w["jobs"]["test"]["steps"] if "setup-python@" in step.get("uses", "")
    )["with"].update({"python-version": "3.13"}),
    "one system for every job": lambda w: w["jobs"]["test"].update({"runs-on": "ubuntu-latest"}),
    "Windows waits for the first job": lambda w: w["jobs"]["test"].update(needs="first"),
    "macOS waits for nothing": lambda w: w["jobs"]["test-macos"].pop("needs"),
}


@pytest.mark.parametrize("broken", BROKEN)
def test_a_workflow_that_would_leave_tests_out_fails(broken: str) -> None:
    # The jobs share one list of steps in the file: apart here, so that one job is changed.
    read = yaml.safe_load(CI.read_text(encoding="utf-8"))
    apart = {name: copy.deepcopy(job) for name, job in read["jobs"].items()}
    workflow = {**read, "env": dict(read["env"]), "jobs": apart}
    held(workflow)
    BROKEN[broken](workflow)
    with pytest.raises((AssertionError, ValueError)):
        held(workflow)
