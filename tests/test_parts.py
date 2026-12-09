"""The suite run in parts: `--part K/N` (tests/conftest.py) and CI's first job, which is four.

A part that held no test, or a test that stood in no part, would pass having tested less
than the whole suite, and nothing would say so. These hold that the parts of a run are the
run, each test once, and that CI asks for every part of the number it names.
"""

from __future__ import annotations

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


def parts_asked(job: dict) -> list[tuple[str, str]]:
    """What each pytest step of a job gives `--part`, as (part, of how many)."""
    asked = []
    for step in job["steps"]:
        run = step.get("run", "")
        if re.search(r"\bpytest\b", run):
            found = re.search(re.escape(PART) + r" (.+?)/(\S+)", run)
            asked.append(found.groups() if found else ("", ""))
    return asked


def held(workflow: dict) -> None:
    """CI's first job asks for every part of one number, in each of its pytest steps, and no
    other job runs a part."""
    first = workflow["jobs"]["first"]
    listed = first["strategy"]["matrix"]["part"]
    count = len(listed)
    assert count > 1 and listed == list(range(1, count + 1)), listed
    asked = parts_asked(first)
    assert len(asked) == 2, "the suite on parallel workers, then the tests that read a clock"
    assert asked == [("${{ matrix.part }}", str(count))] * 2, asked
    assert "${{ matrix.part }}" in first["name"], "the parts' jobs would share one name"
    for name, job in workflow["jobs"].items():
        if name != "first":
            assert not any(part for part, _ in parts_asked(job)), name
            assert PART not in str(job.get("steps")), name


def test_ci_s_first_job_runs_every_part_of_the_suite() -> None:
    held(yaml.safe_load(CI.read_text(encoding="utf-8")))


@pytest.mark.parametrize(
    "broken",
    [
        "a part left out of the list",
        "more parts asked for than listed",
        "a step that runs the whole suite in each part's job",
        "a step that always runs the first part",
        "another job that runs one part",
    ],
)
def test_a_workflow_that_would_leave_tests_out_fails(broken: str) -> None:
    text = CI.read_text(encoding="utf-8")
    asks = "--part ${{ matrix.part }}/4"
    assert text.count(asks) == 2 and text.count("part: [1, 2, 3, 4]") == 1
    whole = '- run: pytest -q -rs -n auto -m "not timing" --durations=50 --durations-min=2\n'
    assert text.count(whole) == 1, "the other platforms' step, which runs the whole suite"
    text = {
        "a part left out of the list": text.replace("part: [1, 2, 3, 4]", "part: [1, 2, 4]"),
        "more parts asked for than listed": text.replace(asks, "--part ${{ matrix.part }}/5"),
        "a step that runs the whole suite in each part's job": text.replace(f" {asks}", "", 1),
        "a step that always runs the first part": text.replace(asks, "--part 1/4", 1),
        "another job that runs one part": text.replace(whole, whole[:-1] + " --part 1/4\n"),
    }[broken]
    with pytest.raises(AssertionError):
        held(yaml.safe_load(text))
