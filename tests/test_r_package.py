"""The R package's own version, and an older copy of it said (#807).

Every copy of `r/manuscriptguard` said it was 0.1.0, so one installed before `control()`,
`dataset()` and `step()` could not be told from the current one, and the analysis found out when
a script failed (the bisphosphonates paper, 2026-11-25). The package now carries the release in
which it last changed. A change to it with the number and the record left alone fails here, and
so does a release that leaves a change waiting, so the raise cannot be forgotten.
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path

import pytest

from manuscript_guard import __version__, hooks, r_package
from manuscript_guard.contracts import load_namespace, load_project
from manuscript_guard.digests import write_digest
from manuscript_guard.gates import check_freshness

REPO = Path(__file__).resolve().parent.parent
R_SCRIPT = 'library(manuscriptguard)\nem <- mg_emitter("analysis/02_model.R")\n'


@pytest.fixture(scope="module")
def tool():
    spec = importlib.util.spec_from_file_location("r_version", REPO / "tools" / "r_version.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ------------------------------------------------------------------ the number and the record


def test_the_package_the_emitter_and_the_record_carry_one_version(tool) -> None:
    held = tool.record()
    assert set(tool.written().values()) == {held["version"]}, (tool.written(), held["version"])
    assert r_package.shipped() == held["version"]
    assert r_package.number(held["version"]) is not None
    assert set(held) <= {"schema", "version", "sha256", "waiting"}


def test_the_package_is_the_one_released_or_is_recorded_as_waiting(tool) -> None:
    """The R code changed and the record did not: run the tool, which records the change. The
    number is the next release's to raise."""
    held, now = tool.record(), tool.digest()
    assert now == held.get("waiting", held["sha256"]), (
        "r/manuscriptguard has changed: run `python tools/r_version.py`, and say in the pull "
        "request that the next release raises the R package's version"
    )
    assert held.get("waiting") != held["sha256"]


def released_with_a_change_waiting(before: str | None, now: str, held: dict) -> bool:
    """Whether the change raises the toolkit's version from `before`, and leaves one waiting. A
    branch behind its base has the older number, and releases nothing (round 1 of #884)."""
    raised = before is not None and r_package.number(before) < r_package.number(now)
    return raised and "waiting" in held


def test_a_release_raises_the_package_s_version_where_it_changed(tool) -> None:
    """A change that raises the toolkit's version leaves no change of the R package waiting:
    `python tools/r_version.py raise`, once the four version lines are written."""
    before = tool.toolkit_at_base()
    if before is None:
        pytest.skip("the commit this change is made on is not here")
    assert not released_with_a_change_waiting(before, __version__, tool.record()), (
        "this release leaves a change of r/manuscriptguard waiting: run "
        "`python tools/r_version.py raise`"
    )


def day_of_another_release(before: str, held_before: dict, now: str, held: dict) -> bool:
    """Whether the change raises the toolkit's version from `before`, and records the day of
    another release, or none (#805): `manuscript-guard cite` would give none. Or it raises
    nothing and moves the record, its version or its day: a branch that put the four lines back
    and not the record, whose day the release itself would then have kept (round 4 of #893), or
    one that gives a release that is out its own day (round 5). A branch behind its base has the
    base's older record, and one may take back a record the toolkit has not reached."""

    def ahead(record: dict) -> bool:
        version = record.get("version")
        return version is not None and r_package.number(version) > r_package.number(now)

    if r_package.number(before) < r_package.number(now):
        return held.get("version") != now or held == held_before
    if before == now and not ahead(held_before):
        return held != held_before
    return ahead(held)


def test_a_release_records_its_day(tool) -> None:
    before = tool.toolkit_at_base()
    if before is None:
        pytest.skip("the commit this change is made on is not here")
    assert not day_of_another_release(
        before, tool.release_at_base(), __version__, tool.release_record()
    ), (
        "src/manuscript_guard/data/release.json is not this release's: where this change raises "
        "the toolkit's version, run `python tools/r_version.py raise`; where it does not, take "
        "the file back as the base has it, or away where the base has none"
    )


def _day(version: str, day: str = "2026-12-01") -> dict:
    return {"version": version, "released": day}


@pytest.mark.parametrize(("before", "held_before", "held", "caught"), [
    ("0.2.518", {}, _day("0.2.519"), False),  # a release
    ("0.2.518", _day("0.2.518"), _day("0.2.519"), False),
    ("0.2.518", _day("0.2.518"), _day("0.2.518"), True),  # one that records no day
    ("0.2.518", {}, {}, True),
    ("0.2.518", _day("0.2.519"), _day("0.2.519"), True),  # or keeps the one left for it
    ("0.2.518", _day("0.2.519"), _day("0.2.519", "2026-12-05"), False),
    ("0.2.519", {}, {}, False),  # a pull request
    ("0.2.519", _day("0.2.519"), _day("0.2.519"), False),
    ("0.2.519", _day("0.2.518"), _day("0.2.518"), False),
    ("0.2.519", _day("0.2.519"), _day("0.2.520"), True),  # one that put the lines back alone
    ("0.2.519", {}, _day("0.2.520"), True),
    ("0.2.519", _day("0.2.519"), {}, True),
    ("0.2.519", _day("0.2.519"), _day("0.2.519", "2026-12-05"), True),  # or kept its own day
    ("0.2.519", _day("0.2.520"), _day("0.2.519"), False),  # one that takes such a record back
    ("0.2.519", _day("0.2.520"), _day("0.2.520"), True),
    ("0.2.520", _day("0.2.520"), _day("0.2.519"), False),  # a branch behind its base
    ("0.2.520", _day("0.2.520"), {}, False),
    ("0.2.520", _day("0.2.520"), _day("0.2.520"), True),
])
def test_only_a_release_moves_the_day_and_to_its_own(
    before: str, held_before: dict, held: dict, caught: bool
) -> None:
    assert day_of_another_release(before, held_before, "0.2.519", held) is caught


def raised_to_a_release_that_is_out(before: str, held_before: str, now: str, held: str) -> bool:
    """Whether the package's number was moved to one the toolkit had already, or has not
    reached: a raise run before the toolkit's lines were written (round 2 of #884). A range of
    several releases may hold the raise of any of them (round 3). A branch behind its base has
    the base's older numbers, the toolkit's and the package's, and only there does the package's
    go down (round 4)."""
    lowered = r_package.number(held) < r_package.number(held_before)
    if held == held_before or lowered and r_package.number(now) < r_package.number(before):
        return False
    return not (r_package.number(before) < r_package.number(held) <= r_package.number(now))


def test_the_package_s_number_moves_with_a_release_and_to_its_own(tool) -> None:
    before = tool.toolkit_at_base()
    record = tool.at_base(tool.RECORD.relative_to(tool.REPO).as_posix())
    if before is None or record is None:
        pytest.skip("the commit this change is made on, or its record, is not here")
    assert not raised_to_a_release_that_is_out(
        before, json.loads(record)["version"], __version__, tool.record()["version"]
    ), (
        "the R package's number is moved, and not to this release's: take the record back whole "
        "as the base has it (src/manuscript_guard/data/r_package.json), and the base's number in "
        "DESCRIPTION and emit.R; then run `python tools/r_version.py`, and, where this change "
        "raises the toolkit's version, `python tools/r_version.py raise`"
    )


@pytest.mark.parametrize(("before", "held_before", "now", "held", "caught"), [
    ("0.2.518", "0.1.0", "0.2.518", "0.1.0", False),  # a pull request
    ("0.2.518", "0.1.0", "0.2.519", "0.2.519", False),  # a release that raises it
    ("0.2.518", "0.2.400", "0.2.519", "0.2.400", False),  # a release that does not
    ("0.2.518", "0.1.0", "0.2.518", "0.2.518", True),  # raised before the lines were written
    ("0.2.518", "0.1.0", "0.2.519", "0.2.518", True),  # and then the lines
    ("0.2.510", "0.1.0", "0.2.520", "0.2.515", False),  # several releases, one of them raising
    ("0.2.519", "0.2.519", "0.2.518", "0.1.0", False),  # a branch behind its base
    ("0.2.518", "0.2.400", "0.2.518", "0.1.0", True),  # lowered, the toolkit standing
    ("0.2.518", "0.2.400", "0.2.519", "0.1.0", True),  # lowered by a release
    ("0.2.519", "0.1.0", "0.2.518", "0.2.518", True),  # behind its base, and stamped by hand
])
def test_only_this_release_s_number_is_one_to_raise_to(
    before, held_before, now, held, caught: bool
) -> None:
    assert raised_to_a_release_that_is_out(before, held_before, now, held) is caught


@pytest.mark.parametrize(("before", "held", "caught"), [
    ("0.2.518", {"waiting": "a"}, True),
    ("0.2.518", {}, False),
    ("0.2.519", {"waiting": "a"}, False),
    ("0.2.520", {"waiting": "a"}, False),
    (None, {"waiting": "a"}, False),
])
def test_only_a_release_with_a_change_waiting_is_one(before, held: dict, caught: bool) -> None:
    """A pull request that changes the package leaves it waiting and moves no number."""
    assert released_with_a_change_waiting(before, "0.2.519", held) is caught


@pytest.fixture
def copied(tool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """The tool over a copy of the package and its record, as released, nothing waiting."""
    import shutil

    package = tmp_path / "r" / "manuscriptguard"
    shutil.copytree(tool.PACKAGE, package)
    record = tmp_path / "r_package.json"
    places = {package / path.relative_to(tool.PACKAGE): pattern
              for path, pattern in tool.PLACES.items()}  # fmt: skip
    monkeypatch.setattr(tool, "PLACES", places)
    monkeypatch.setattr(tool, "PACKAGE", package)
    monkeypatch.setattr(tool, "REPO", tmp_path)
    monkeypatch.setattr(tool, "RECORD", record)
    monkeypatch.setattr(tool, "RELEASE", tmp_path / "release.json")
    monkeypatch.setattr(tool, "today", lambda: "2026-12-01")
    monkeypatch.setattr(tool, "toolkit", lambda: "9.9.9")
    monkeypatch.setattr(tool, "toolkit_at_base", lambda: "9.9.8")
    # The number the tests expect, whatever the last release gave the package.
    for path, pattern in places.items():
        numbered = pattern.sub(lambda found: f"{found[1]}0.1.0{found[3]}", tool._text(path))
        path.write_text(numbered, encoding="utf-8", newline="")
    tool._write({"schema": "manuscript-guard/r-package/1", "version": "0.1.0",
                 "sha256": tool.digest()})  # fmt: skip
    return tool


def _changed(tool) -> None:
    path = tool.PACKAGE / "R" / "quality.R"
    path.write_bytes(path.read_bytes() + b"\n# a change\n")


def test_a_change_is_recorded_as_waiting_and_raised_at_the_release(copied) -> None:
    assert "as it should be" in copied.note()
    _changed(copied)
    assert "recorded as changed" in copied.note()
    assert copied.record()["waiting"] == copied.digest()
    assert set(copied.written().values()) == {copied.record()["version"]} == {"0.1.0"}
    assert "is now 9.9.9" in copied.raise_version()
    assert copied.record() == {"schema": "manuscript-guard/r-package/1", "version": "9.9.9",
                               "sha256": copied.digest()}  # fmt: skip
    assert set(copied.written().values()) == {"9.9.9"}


def test_a_release_moves_nothing_where_the_package_did_not_change(copied) -> None:
    before = copied.RECORD.read_bytes()
    assert "its version stays" in copied.raise_version()
    assert copied.RECORD.read_bytes() == before
    assert set(copied.written().values()) == {"0.1.0"}


def test_a_release_records_its_day_once_whether_the_package_changed_or_not(
    copied, monkeypatch
) -> None:
    """`manuscript-guard cite` gives a citation the day the version's own release recorded
    (Basile, 2026-11-30), and none otherwise."""
    from manuscript_guard import software

    assert copied.release_record() == {}
    assert "gives 9.9.9 the day 2026-12-01" in copied.raise_version()
    assert copied.release_record() == {"schema": software.SCHEMA, "version": "9.9.9",
                                       "released": "2026-12-01"}  # fmt: skip
    # Run again another day, for a change that came in with main, the release keeps its day.
    monkeypatch.setattr(copied, "today", lambda: "2026-12-02")
    _changed(copied)
    assert "has 9.9.9 already" in copied.raise_version()
    assert copied.release_record()["released"] == "2026-12-01"
    # The lines written again for another number: that release's day.
    monkeypatch.setattr(copied, "toolkit", lambda: "9.9.10")
    monkeypatch.setattr(copied, "at_base", lambda _path: '{"version": "0.1.0"}')
    copied.raise_version()
    assert copied.release_record()["version"] == "9.9.10"
    assert copied.release_record()["released"] == "2026-12-02"
    copied.RELEASE.write_text("[", encoding="utf-8")
    assert copied.release_record() == {}


def test_a_day_left_for_the_number_by_a_branch_that_released_nothing_is_not_kept(
    copied, monkeypatch
) -> None:
    """Round 4 of #893: the branch put the four lines back and not the record, and the release
    kept its earlier day."""
    left = json.dumps({"schema": "manuscript-guard/release/1", "version": "9.9.9",
                       "released": "2026-11-30"})  # fmt: skip
    copied.RELEASE.write_text(left, encoding="utf-8")
    monkeypatch.setattr(copied, "at_base", lambda path: left if path == "release.json" else None)
    assert "gives 9.9.9 the day 2026-12-01" in copied.raise_version()
    monkeypatch.setattr(copied, "today", lambda: "2026-12-02")
    assert "has 9.9.9 already" in copied.raise_version()
    assert copied.release_record()["released"] == "2026-12-01"


@pytest.mark.parametrize("release", ["9.9.8", "9.9.7"])
def test_no_day_is_recorded_of_a_release_that_is_out(copied, monkeypatch, capsys, release) -> None:
    """Run before the four lines are written, with nothing of the package to raise."""
    monkeypatch.setattr(copied, "toolkit", lambda: release)
    assert copied.main(["raise"]) == 1
    assert "write the four version lines first" in capsys.readouterr().err
    assert not copied.RELEASE.exists()


def test_a_change_taken_back_is_no_longer_waiting(copied) -> None:
    path = copied.PACKAGE / "R" / "quality.R"
    kept = path.read_bytes()
    _changed(copied)
    copied.note()
    path.write_bytes(kept)
    copied.note()
    assert "waiting" not in copied.record()


def test_the_digest_leaves_out_line_endings_and_the_version_itself(copied) -> None:
    """Git gives a checkout either line ending, and the raise must not be a change."""
    before = copied.digest()
    for path in copied.PACKAGE.rglob("*"):
        if path.is_file():
            path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    assert copied.digest() == before
    for path, pattern in copied.PLACES.items():
        path.write_text(pattern.sub(r"\g<1>7.7.7\g<3>", copied._text(path)), encoding="utf-8")
    assert copied.digest() == before


def test_the_digest_is_of_the_package_and_of_nothing_else_in_its_folder(copied) -> None:
    """Round 1 of #884: a plot R left there was decoded as text, and a note was hashed."""
    before = copied.digest()
    (copied.PACKAGE / "Rplots.pdf").write_bytes(b"\xff\xfe")
    (copied.PACKAGE / "notes.txt").write_text("a note\n", encoding="utf-8")
    (copied.PACKAGE / "R" / ".Rhistory").write_text("x\n", encoding="utf-8")
    assert copied.digest() == before
    (copied.PACKAGE / "inst" / "extdata" / "more.json").write_text("{}\n", encoding="utf-8")
    assert copied.digest() != before


def test_every_file_of_the_package_is_in_the_digest(tool) -> None:
    """A folder of a kind the tool does not list would change unseen."""
    tracked = tool._git("ls-files", "r/manuscriptguard")
    if not tracked:
        pytest.skip("not a git checkout of this repository")
    held = {path.relative_to(tool.REPO).as_posix() for path in tool._files()}
    assert held == set(tracked.splitlines())


def test_a_bump_that_raised_already_raises_again(copied, monkeypatch) -> None:
    """Round 3 of #884: another change of the package came in with main, or another release
    took the number."""
    _changed(copied)
    copied.raise_version()
    _changed(copied)
    assert "is now 9.9.9" in copied.raise_version()
    assert copied.record()["sha256"] == copied.digest()
    monkeypatch.setattr(copied, "toolkit", lambda: "9.9.10")
    monkeypatch.setattr(copied, "at_base", lambda _path: '{"version": "0.1.0"}')
    assert "is now 9.9.10" in copied.raise_version()
    assert "its version stays" in copied.raise_version()


def test_a_raise_withdrawn_is_waiting_again(copied, monkeypatch) -> None:
    """Round 6 of #884: with the number alone put back, the record held the changed package as
    the one released, and the change shipped under the old number. The record comes back whole."""
    before = copied.record()
    _changed(copied)
    copied.raise_version()
    copied._write(before)
    for path, pattern in copied.PLACES.items():
        path.write_text(pattern.sub(r"\g<1>0.1.0\g<3>", copied._text(path)), encoding="utf-8")
    assert "recorded as changed" in copied.note()
    assert copied.record() == {**before, "waiting": copied.digest()}


@pytest.mark.parametrize("release", ["9.9.8", "9.9.7", "0.1.0", "0.0.9"])
def test_a_raise_to_a_number_already_past_is_refused(copied, monkeypatch, capsys, release) -> None:
    """Run before the four version lines are written, it would stamp a release that is out: the
    toolkit's own last one, which the package's number is often far behind."""
    _changed(copied)
    before = {path: path.read_bytes() for path in copied.PLACES}
    monkeypatch.setattr(copied, "toolkit", lambda: release)
    assert copied.main(["raise"]) == 1
    assert "write the four version lines first" in capsys.readouterr().err
    assert {path: path.read_bytes() for path in copied.PLACES} == before


def test_a_raise_that_cannot_tell_what_is_out_is_refused(copied, monkeypatch, capsys) -> None:
    _changed(copied)
    monkeypatch.setattr(copied, "toolkit_at_base", lambda: None)
    assert copied.main(["raise"]) == 1
    assert "git fetch origin" in capsys.readouterr().err
    assert set(copied.written().values()) == {"0.1.0"}


def test_a_raise_waits_for_the_merge_to_be_committed(
    copied, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    """Round 4 of #884: `main`'s own raise, in the files and not yet in the branch, read as this
    branch's, and the package was raised again with nothing changed."""
    import subprocess

    def git(*args: str) -> None:
        who = ["-c", "user.name=a", "-c", "user.email=a@example.org"]
        subprocess.run(["git", "-C", str(copied.REPO), *who, *args], check=True,
                       capture_output=True)  # fmt: skip

    git("init", "-q", "-b", "main")
    (copied.REPO / "a").write_text("one", encoding="utf-8")
    git("add", "a")
    git("commit", "-q", "-m", "one")
    assert not copied.merging()
    git("checkout", "-q", "-b", "other")
    (copied.REPO / "b").write_text("two", encoding="utf-8")
    git("add", "b")
    git("commit", "-q", "-m", "two")
    git("checkout", "-q", "main")
    git("merge", "-q", "--no-ff", "--no-commit", "other")
    assert copied.merging()
    _changed(copied)
    assert copied.main(["raise"]) == 1
    assert "a merge is under way" in capsys.readouterr().err
    assert set(copied.written().values()) == {"0.1.0"}
    git("commit", "-q", "-m", "merged")
    assert not copied.merging()
    assert copied.main(["raise"]) == 0 and set(copied.written().values()) == {"9.9.9"}


def test_the_tool_refuses_what_it_does_not_know(tool, capsys) -> None:
    assert tool.main(["0.3.0"]) == 2
    assert "raise" in capsys.readouterr().err


# --------------------------------------------------------------------- versions and libraries


@pytest.mark.parametrize(("version", "older"), [
    ("0.1.0", True), ("0.2.99", True), ("0.2.518", False), ("0.2.519", False), ("0.3", False),
    ("0.2", True), ("1.0.0", False), ("", False), ("0.2.x", False), (None, False), (2, False),
    ("0.2.518.0", False), ("9" * 5000, False), ("0.2." + "9" * 5000, False),
])
def test_an_older_version_is_told_by_its_numbers(
    version, older: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """As numbers: 0.2.99 is older than 0.2.518. One that does not read is not said to be."""
    monkeypatch.setattr(r_package, "shipped", lambda: "0.2.518")
    assert r_package.older(version) is older


def installed(library: Path, version: str) -> Path:
    folder = library / "manuscriptguard"
    folder.mkdir(parents=True)
    (folder / "DESCRIPTION").write_text(
        f"Package: manuscriptguard\r\nVersion: {version}\r\nTitle: T\r\n", encoding="utf-8")
    return folder


def test_a_copy_is_found_in_the_libraries_the_environment_names(tmp_path: Path) -> None:
    # By their numbers: as text 0.2.99 comes after 0.2.518.
    installed(tmp_path / "a", "0.2.99")
    installed(tmp_path / "b", "0.2.518")
    (tmp_path / "empty").mkdir()
    env = {r_package.LIBRARIES: os.pathsep.join(str(tmp_path / n) for n in ("a", "b", "empty"))}
    found = r_package.newest(tmp_path, env)
    assert found == r_package.Copy("0.2.518", tmp_path / "b" / "manuscriptguard")
    assert r_package.newest(tmp_path, {r_package.LIBRARIES: ""}) is None


@pytest.mark.parametrize("place", ["windows/R-4.5/x86_64-w64-mingw32", "R-4.3/aarch64-linux"])
def test_the_project_s_own_renv_library_is_the_one_read(tmp_path: Path, place: str) -> None:
    """An analysis under renv runs on the project's library, whatever the machine has."""
    library = tmp_path / "renv" / "library" / place
    installed(library, "0.1.0")
    (library / "BH" / "include" / "manuscriptguard").mkdir(parents=True)
    installed(library / "00LOCK-manuscriptguard", "0.0.1")
    (tmp_path / "renv.lock").write_text("{}", encoding="utf-8")
    installed(tmp_path / "machine", "0.2.500")
    env = {"R_LIBS_USER": str(tmp_path / "machine")}
    assert library in r_package.libraries(tmp_path, env)
    assert r_package.newest(tmp_path, env) == r_package.Copy("0.1.0", library / "manuscriptguard")


@pytest.mark.parametrize("marker", ["renv.lock", "renv/activate.R"])
def test_a_project_under_renv_is_not_told_of_the_machine_s_copy(
    tmp_path: Path, marker: str
) -> None:
    """Its library is not restored, or is kept elsewhere: renv does not look in the machine's."""
    (tmp_path / marker).parent.mkdir(exist_ok=True)
    (tmp_path / marker).write_text("", encoding="utf-8")
    installed(tmp_path / "machine", "0.1.0")
    assert r_package.newest(tmp_path, {"R_LIBS_USER": str(tmp_path / "machine")}) is None


def test_the_environment_s_libraries_and_the_usual_ones_are_both_looked_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(r_package, "_usual", lambda _env, _home: iter([tmp_path / "usual"]))
    env = {"R_LIBS_USER": str(tmp_path / "named")}
    assert r_package.libraries(tmp_path, env) == [tmp_path / "named", tmp_path / "usual"]


@pytest.mark.parametrize("broken", [RuntimeError("no home"), OSError("no answer")])
def test_a_library_that_cannot_be_looked_in_says_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, broken: Exception
) -> None:
    def fails(*_args, **_kwargs):
        raise broken

    monkeypatch.setattr(r_package, "_usual", fails)
    assert r_package.older_copy(tmp_path, {}) is None


def test_a_home_nobody_has_is_left_out(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def nobody(self):
        raise RuntimeError("could not determine home directory")

    monkeypatch.setattr(Path, "expanduser", nobody)
    assert r_package._named({"R_LIBS": "~nosuchuser/lib"}) == []


def test_a_finding_does_not_name_whose_computer_it_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    installed(tmp_path / "ada" / "R" / "win-library" / "4.5", "0.1.0")
    monkeypatch.setattr(r_package, "shipped", lambda: "0.2.518")
    monkeypatch.setattr(r_package.Path, "home", lambda: tmp_path / "ada")
    env = {r_package.LIBRARIES: str(tmp_path / "ada" / "R" / "win-library" / "4.5")}
    said = r_package.older_copy(tmp_path, env)
    assert "(~/R/win-library/4.5/manuscriptguard)" in said and "ada" not in said


@pytest.mark.parametrize(("script", "text", "found"), [
    ("02_model.R", "em <- mg_emitter('x.R')\n", True),
    ("02_model.Rmd", "```{r}\nlibrary(manuscriptguard)\n```\n", True),
    ("paper/02_model.qmd", "library(manuscriptguard)\n", True),
    ("02_model.R", "plot(1:10)\n", False),
    ("02_model.py", "# manuscriptguard\n", False),
    (".venv/x.R", "library(manuscriptguard)\n", False),
    ("renv/activate.R", "library(manuscriptguard)\n", False),
])
def test_an_analysis_is_the_r_package_s_where_a_script_names_it(
    tmp_path: Path, script: str, text: str, found: bool
) -> None:
    """Round 1 of #884: any R file under `analysis/` counted, a virtual environment's too."""
    (tmp_path / script).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / script).write_text(text, encoding="utf-8")
    assert r_package.in_r(tmp_path, []) is found
    assert r_package.in_r(tmp_path, ["manuscriptguard"])


def test_a_library_r_names_by_a_pattern_is_left_out(tmp_path: Path) -> None:
    env = {"R_LIBS_USER": "%LOCALAPPDATA%/R/win-library/%v",
           "R_LIBS": os.pathsep.join([str(tmp_path / "one"), ""])}  # fmt: skip
    named = r_package._named(env)
    assert named == [tmp_path / "one"]


@pytest.mark.parametrize("platform", ["win32", "darwin", "linux"])
def test_the_person_s_library_is_looked_in_on_each_system(
    platform: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    where = {"win32": "R/win-library/4.5", "darwin": "Library/R/arm64/4.5/library",
             "linux": "R/x86_64-pc-linux-gnu-library/4.5"}[platform]  # fmt: skip
    (tmp_path / where).mkdir(parents=True)
    monkeypatch.setattr(r_package.sys, "platform", platform)
    looked = list(r_package._usual({"LOCALAPPDATA": str(tmp_path)}, tmp_path))
    assert tmp_path / where in looked


@pytest.mark.parametrize("text", [None, "Package: manuscriptguard\n", "Version: \n",
                                  "Version: devel\n"])
def test_a_copy_whose_version_does_not_read_is_as_none(tmp_path: Path, text) -> None:
    folder = tmp_path / "manuscriptguard"
    folder.mkdir()
    if text is not None:
        (folder / "DESCRIPTION").write_text(text, encoding="utf-8")
    assert r_package.newest(tmp_path, {r_package.LIBRARIES: str(tmp_path)}) is None


# ------------------------------------------------------------------------- what check says


def _written_by(project: Path, name: str, version: str | None) -> Path:
    fragment = sorted((project / "results").glob("*.json"))[0]
    document = json.loads(fragment.read_text(encoding="utf-8"))
    document["provenance"]["tool"] = {"name": name, **({"version": version} if version else {})}
    fragment.write_text(json.dumps(document, indent=2), encoding="utf-8")
    write_digest(fragment)
    return fragment


def _said(project: Path) -> list:
    loaded, _ = load_project(project)
    _namespace, results, _literature, _ = load_namespace(loaded)
    return [f for f in check_freshness(loaded, results).findings if f.code.startswith("r-")]


@pytest.fixture
def shipped_0_2_518(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(r_package, "shipped", lambda: "0.2.518")


@pytest.mark.usefixtures("shipped_0_2_518")
def test_results_an_older_r_emitter_wrote_are_a_warning(project: Path) -> None:
    fragment = _written_by(project, "manuscriptguard", "0.1.0")
    (said,) = _said(project)
    assert (said.code, said.severity, said.path) == ("r-emitter-older", "warn", fragment)
    assert "(0.2.518)" in said.message and f"{fragment.name} (0.1.0)" in said.message
    assert "remotes::install_github(" in said.hint


@pytest.mark.usefixtures("shipped_0_2_518")
@pytest.mark.parametrize(("name", "version"), [
    ("manuscriptguard", "0.2.518"), ("manuscriptguard", "0.3.0"), ("manuscriptguard", None),
    ("manuscript-guard", "0.1.0"),
])
def test_results_no_older_r_emitter_wrote_say_nothing(
    project: Path, name: str, version: str | None
) -> None:
    _written_by(project, name, version)
    assert _said(project) == []


@pytest.mark.usefixtures("shipped_0_2_518")
def test_an_older_package_installed_is_a_warning_where_the_analysis_is_r_s(
    project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = installed(tmp_path / "library", "0.1.0")
    monkeypatch.setenv(r_package.LIBRARIES, str(tmp_path / "library"))
    assert _said(project) == [], "the example's analysis is in Python"
    (project / "analysis" / "02_model.R").write_text(R_SCRIPT, encoding="utf-8")
    (said,) = _said(project)
    assert (said.code, said.severity) == ("r-package-older", "warn")
    assert "0.1.0" in said.message and r_package._shown(folder) in said.message
    assert "remotes::install_github(" in said.hint


@pytest.mark.usefixtures("shipped_0_2_518")
def test_a_copy_as_new_as_the_one_shipped_is_not_said(
    project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nor is an older copy beside it, which another version of R has (Known gaps)."""
    (project / "analysis" / "02_model.R").write_text(R_SCRIPT, encoding="utf-8")
    installed(tmp_path / "old", "0.1.0")
    installed(tmp_path / "new", "0.2.518")
    monkeypatch.setenv(r_package.LIBRARIES,
                       os.pathsep.join(str(tmp_path / n) for n in ("old", "new")))  # fmt: skip
    assert _said(project) == []


@pytest.mark.usefixtures("shipped_0_2_518")
def test_the_session_start_says_an_older_package_is_installed(
    project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    installed(tmp_path / "library", "0.1.0")
    monkeypatch.setenv(r_package.LIBRARIES, str(tmp_path / "library"))
    payload = {"cwd": str(project), "source": "startup"}
    assert hooks.stale_r_notice(payload) is None, "the analysis is in Python"
    (project / "analysis" / "02_model.R").write_text(R_SCRIPT, encoding="utf-8")
    said = hooks.stale_r_notice(payload)
    assert said is not None and "0.1.0" in said and "remotes::install_github(" in said
    assert hooks.stale_r_notice({"cwd": str(tmp_path), "source": "startup"}) is None


@pytest.mark.usefixtures("shipped_0_2_518")
def test_the_notice_is_in_the_session_start_s_output(
    project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    installed(tmp_path / "library", "0.1.0")
    monkeypatch.setenv(r_package.LIBRARIES, str(tmp_path / "library"))
    monkeypatch.setattr(hooks, "_status_line", lambda _payload: None)
    (project / "analysis" / "02_model.R").write_text(R_SCRIPT, encoding="utf-8")
    assert hooks.session_start({"cwd": str(project), "source": "startup"}) == 0
    assert "the R package manuscriptguard installed on this computer" in capsys.readouterr().out
    assert hooks.session_start({"cwd": str(project), "source": "compact"}) == 0
    assert "R package" not in capsys.readouterr().out


# ------------------------------------------------------------------- the package's README


def _readme(project: Path) -> str:
    from manuscript_guard.deposit import texts

    loaded, _ = load_project(project)
    _namespace, results, _literature, _ = load_namespace(loaded)
    return texts.readme(loaded, results, [], [], False, False)


@pytest.mark.parametrize(("version", "ref"), [("0.2.400", 'ref = "v0.2.400"'), ("0.1.0", None)])
def test_a_package_s_readme_installs_the_r_emitter_by_its_own_number(
    project: Path, version: str, ref: str | None
) -> None:
    """Round 1 of #884: every fragment's number went into `pip install manuscript-guard==`, and
    the R package's is no release of the toolkit the results were written with. A number whose
    release was passed over has no tag, and one from before the package had its own is no
    release (round 2)."""
    _written_by(project, "manuscriptguard", version)
    said = _readme(project)
    assert f"manuscript-guard=={version}" not in said
    assert f"the R package manuscriptguard {version}" in said
    assert "remotes::install_github(" in said
    if ref:
        assert f", {ref})" in said and "or the next tag after it" in said
    else:
        assert "ref =" not in said and "which release that was is not known" in said


def test_a_readme_installs_the_r_package_once(project: Path) -> None:
    """Round 3 of #884: a second step, for the results of a version with no number, put the
    current package in place of the one the first named."""
    first = _written_by(project, "manuscriptguard", "0.2.400")
    other = first.with_name("zz_other.json")
    document = json.loads(first.read_text(encoding="utf-8"))
    document["provenance"]["tool"]["version"] = "0.1.0"
    document["values"] = {"another.n": {"value": 1, "display": "1"}}
    document = {key: document[key] for key in ("schema", "provenance", "values")}
    other.write_text(json.dumps(document), encoding="utf-8")
    write_digest(other)
    said = _readme(project)
    assert said.count("remotes::install_github(") == 1
    assert 'ref = "v0.2.400"' in said
    assert "The release of a script whose session names 0.1.0 is not known" in said
    # Two that are releases: the newest, by its numbers, and said to be one of them (round 4).
    document["provenance"]["tool"]["version"] = "0.2.1000"
    other.write_text(json.dumps(document), encoding="utf-8")
    write_digest(other)
    said = _readme(project)
    assert said.count("remotes::install_github(") == 1 and 'ref = "v0.2.1000"' in said
    assert "(0.2.1000 is the newest of those the sessions above name)" in said
    assert "is not known" not in said
    # And one that is none, beside them: only it is said to be unknown (round 5).
    third = first.with_name("zz_third.json")
    document["provenance"]["tool"]["version"] = "0.1.0"
    document["values"] = {"a_third.n": {"value": 1, "display": "1"}}
    third.write_text(json.dumps(document), encoding="utf-8")
    write_digest(third)
    said = _readme(project)
    assert said.count("remotes::install_github(") == 1 and 'ref = "v0.2.1000"' in said
    assert "The release of a script whose session names 0.1.0 is not known" in said


def test_a_readme_says_what_the_toolkit_is_for_where_r_alone_wrote_the_results(
    project: Path,
) -> None:
    assert "which the scripts write their results with: `pip install" in _readme(project)
    for path in (project / "results").glob("*.json"):
        document = json.loads(path.read_text(encoding="utf-8"))
        document["provenance"]["tool"] = {"name": "manuscriptguard", "version": "0.2.400"}
        path.write_text(json.dumps(document), encoding="utf-8")
    said = _readme(project)
    assert "which the scripts write their results with: `pip install" not in said
    assert "Install manuscript-guard, which checks the results and runs the analysis again" in said


def test_a_library_a_link_leads_to_is_named_where_it_is_looked_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Round 2 of #884: renv links a package from its cache, and a home library may be a link."""
    monkeypatch.setattr(r_package.Path, "home", lambda: tmp_path / "ada")
    monkeypatch.setattr(r_package.Path, "resolve", lambda self: Path(tmp_path / "elsewhere"))
    assert r_package._shown(tmp_path / "ada" / "R" / "lib") == "~/R/lib"
