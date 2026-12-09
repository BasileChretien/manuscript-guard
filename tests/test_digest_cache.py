"""The digests of large inputs, kept between runs of `check` (#809).

A study of a pharmacovigilance database declares several gigabytes of extract, and `check`
read them all, on every run, beside the analyses reading them too (the bisphosphonates paper,
2026-11-26). What a run before submission answers from the cache is a digest taken of the
same path at the same size and time; everything a paper is sent on reads its inputs whole.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from manuscript_guard import digest_cache
from manuscript_guard.cli import main
from manuscript_guard.digests import digests_once, input_digest, keep_digests
from manuscript_guard.emit import Emitter
from manuscript_guard.running import gate_run

LARGE = digest_cache.SMALLEST
CRLF = bytes([13, 10])
#: A time well before this run: a file written just before it is read is not kept.
LONG_AGO = 1_700_000_000_000_000_000


@pytest.fixture(autouse=True)
def outside_ci(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CI", raising=False)


def codes(report) -> set[str]:
    return {finding.code for finding in report.findings}


def declared(project: Path, name: str = "extract.parquet", size: int = LARGE) -> Path:
    """An input of `size` bytes a script's fragment declares, last written long ago."""
    target = project / "data" / name
    target.write_bytes((bytes(range(256)) * (size // 256 + 1))[:size])
    os.utime(target, ns=(LONG_AGO, LONG_AGO))
    script = project / "analysis" / "09_large.py"
    script.write_text("# reads the extract\n", encoding="utf-8")
    em = Emitter(script, inputs=[target], root=project)
    em.value("large.n", 1)
    em.write(project / "results" / "09_large.json")
    return target


def cache_of(project: Path) -> Path:
    return project / "build" / ".cache" / "digests.json"


def opened(monkeypatch: pytest.MonkeyPatch, target: Path) -> list[str]:
    """The modes `target` is opened in from now on, in order."""
    import pathlib

    modes: list[str] = []
    real = pathlib.Path.open
    wanted = target.resolve()

    def counting(self, mode="r", *args, **kwargs):
        if Path(self).resolve() == wanted:
            modes.append(mode)
        return real(self, mode, *args, **kwargs)

    monkeypatch.setattr(pathlib.Path, "open", counting)
    return modes


def rewritten_alike(target: Path) -> None:
    """The limit: other bytes of the same size, at the same path, with the same time."""
    stamp = target.stat()
    target.write_bytes(bytes(reversed(target.read_bytes())))
    os.utime(target, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    assert (target.stat().st_size, target.stat().st_mtime_ns) == (
        stamp.st_size, stamp.st_mtime_ns)  # fmt: skip


@pytest.mark.parametrize("name", ["extract.parquet", "extract.csv"])
def test_a_large_input_unchanged_is_not_read_by_the_next_check(
    project: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    target = declared(project, name)
    read = opened(monkeypatch, target)
    for _ in range(3):
        report, *_rest = gate_run(project, cached=True)
        assert "input-changed" not in codes(report)
    assert len(read) == 1, f"read {len(read)} times in three runs"


@pytest.mark.parametrize("change", ["size", "time", "both"])
def test_a_large_input_whose_size_or_time_changed_is_read_again(
    project: Path, change: str
) -> None:
    target = declared(project)
    assert "input-changed" not in codes(gate_run(project, cached=True)[0])
    data = bytes(reversed(target.read_bytes()))
    target.write_bytes(data + b"\0" if change in ("size", "both") else data)
    when = LONG_AGO if change == "size" else LONG_AGO + 10**9
    os.utime(target, ns=(when, when))
    assert "input-changed" in codes(gate_run(project, cached=True)[0])


def test_a_small_input_is_read_every_time(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """One whose reading costs nothing is never answered from the cache, so the example, and
    most projects, keep none."""
    target = declared(project, size=LARGE - 1)
    read = opened(monkeypatch, target)
    for _ in range(2):
        gate_run(project, cached=True)
    assert len(read) == 2
    assert not cache_of(project).exists()


def test_an_input_written_just_before_it_is_read_is_not_kept(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rewritten to the same size within one tick of the clock, it would look unchanged: FAT
    stamps a file every two seconds. An hour here, since a run may take longer than that."""
    assert digest_cache.SETTLED >= 2 * 10**9
    monkeypatch.setattr(digest_cache, "SETTLED", 3600 * 10**9)
    target = declared(project)
    os.utime(target)
    gate_run(project, cached=True)
    assert not cache_of(project).exists()


def test_an_input_dated_ahead_of_this_clock_is_not_kept(project: Path) -> None:
    target = declared(project)
    ahead = 4_102_444_800 * 10**9  # the first day of 2100
    os.utime(target, ns=(ahead, ahead))
    gate_run(project, cached=True)
    assert not cache_of(project).exists()


def test_an_input_that_changes_while_it_is_read_is_not_kept(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from manuscript_guard import digests

    target = declared(project)
    real = digests._spellings

    def meanwhile(path: Path, suffixes):
        found = list(real(path, suffixes))
        if Path(path).resolve() == target.resolve():
            os.utime(target, ns=(LONG_AGO + 5 * 10**9, LONG_AGO + 5 * 10**9))
        return iter(found)

    monkeypatch.setattr(digests, "_spellings", meanwhile)
    gate_run(project, cached=True)
    assert not cache_of(project).exists()


def test_a_file_rewritten_with_its_size_and_time_kept_is_found_at_submission_only(
    project: Path,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A large input rewritten with its size and its
    time kept"): the cache answers for it until submission, where every input is read."""
    target = declared(project)
    gate_run(project, cached=True)
    rewritten_alike(target)
    assert "input-changed" not in codes(gate_run(project, cached=True)[0])
    assert "input-changed" in codes(gate_run(project, cached=True, submission=True)[0])
    assert "input-changed" in codes(gate_run(project, cached=True, stage="submission")[0])
    assert "input-changed" in codes(gate_run(project)[0])


def test_a_project_at_submission_reads_every_input(project: Path) -> None:
    """Its stage is in paper.yaml, and no option says it."""
    target = declared(project)
    gate_run(project, cached=True)
    rewritten_alike(target)
    assert main(["set", "stage", "submission", "--path", str(project)]) == 0
    assert "input-changed" in codes(gate_run(project, cached=True)[0])


@pytest.mark.parametrize(("ci", "asked"), [("true", False), ("woodpecker", False),
                                           ("false", True), ("", True)])  # fmt: skip
def test_a_runner_s_own_value_is_ci(monkeypatch: pytest.MonkeyPatch, ci: str, asked: bool) -> None:
    monkeypatch.setenv("CI", ci)
    assert digest_cache.wanted(at_submission=False) is asked


def test_a_run_in_ci_reads_every_input(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A workflow may restore `build/` from another run."""
    target = declared(project)
    gate_run(project, cached=True)
    rewritten_alike(target)
    monkeypatch.setenv("CI", "true")
    kept = cache_of(project).read_bytes()
    assert "input-changed" in codes(gate_run(project, cached=True)[0])
    assert cache_of(project).read_bytes() == kept, "and it writes none"


def test_check_next_and_the_status_line_ask_for_the_cache_and_a_build_does_not(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from manuscript_guard import hooks, running

    asked: list[tuple[str, bool]] = []
    real = running.gate_run
    now = ""

    def noted(*args, **kwargs):
        asked.append((now, kwargs.get("cached", False)))
        return real(*args, **kwargs)

    monkeypatch.setattr(running, "gate_run", noted)
    for now, run in (  # noqa: B007
        ("check", lambda: main(["check", str(project)])),
        ("next", lambda: main(["next", str(project)])),
        ("status", lambda: hooks._status_of(project)),
        ("build", lambda: main(["build", str(project), "--offline", "--skip-checks"])),
        ("submit", lambda: main(["submit", str(project)])),
        ("deposit", lambda: main(["deposit", str(project), "--target", "zenodo",
                                  "--bundle", "release"])),
        ("the submission hook", lambda: hooks._submission_refusal(project)),
    ):
        run()
    told = {name: {kept for at, kept in asked if at == name} for name, _ in asked}
    assert told["check"] == told["next"] == told["status"] == {True}, told
    for name in ("build", "submit", "deposit", "the submission hook"):
        assert told[name] == {False}, (name, told)


@pytest.mark.parametrize("written", [
    "", "{", "[]", "null", '{"schema": "another/1", "files": {}}',
    '{"schema": "manuscript-guard/digests/1", "version": "0.0.1", "files": {}}',
], ids=["empty", "cut", "a list", "null", "another schema", "another release"])  # fmt: skip
def test_a_cache_that_does_not_read_or_is_another_release_s_is_as_none(
    project: Path, written: str
) -> None:
    target = declared(project)
    gate_run(project, cached=True)
    made = cache_of(project).read_bytes()
    rewritten_alike(target)
    if '"0.0.1"' in written:
        written = made.decode().replace(digest_cache.__version__, "0.0.1")
    cache_of(project).write_text(written, encoding="utf-8")
    assert "input-changed" in codes(gate_run(project, cached=True)[0])


@pytest.mark.parametrize("entry", [
    None, [], ["1", 2, ["0" * 64]], [True, 2, ["0" * 64]], [1, 2, []], [1, 2, ["0" * 63]],
    [1, 2, "0" * 64], [1, 2, ["0" * 64], 4],
], ids=str)  # fmt: skip
def test_an_entry_that_is_not_one_this_writes_is_left_out(tmp_path: Path, entry) -> None:
    file = tmp_path / digest_cache.PLACE
    file.parent.mkdir()
    good = [1, 2, ["0" * 64]]
    file.write_text(json.dumps({"schema": digest_cache.SCHEMA, "version": digest_cache.__version__,
                                "files": {"a": entry, "b": good}}), encoding="utf-8")  # fmt: skip
    assert digest_cache.DigestCache.at(tmp_path).before == {"b": good}


def test_an_input_no_longer_declared_leaves_the_cache(project: Path) -> None:
    declared(project)
    gate_run(project, cached=True)
    assert len(json.loads(cache_of(project).read_text(encoding="utf-8"))["files"]) == 1
    for path in (project / "results").glob("09_large.json*"):
        path.unlink()
    gate_run(project, cached=True)
    assert json.loads(cache_of(project).read_text(encoding="utf-8"))["files"] == {}


def test_a_build_folder_that_cannot_be_written_to_keeps_none(project: Path) -> None:
    """`build` is a file here, so nothing can be kept under it: the check runs as it would."""
    import shutil

    target = declared(project)
    shutil.rmtree(project / "build", ignore_errors=True)
    (project / "build").write_text("not a folder\n", encoding="utf-8")
    assert "input-changed" not in codes(gate_run(project, cached=True)[0])
    rewritten_alike(target)
    assert "input-changed" in codes(gate_run(project, cached=True)[0])


@pytest.mark.parametrize("refused", ["mkdir", "write_text", "replace"])
def test_a_cache_that_cannot_be_written_stops_nothing(
    project: Path, monkeypatch: pytest.MonkeyPatch, refused: str
) -> None:
    """Round 1 of #882: taking the half-written file away failed for the same reason, and the
    error left the run after its gates had finished."""
    import pathlib

    declared(project)
    real = {"mkdir": pathlib.Path.mkdir, "write_text": pathlib.Path.write_text,
            "unlink": pathlib.Path.unlink}  # fmt: skip

    def refuse(name):
        def call(self, *args, **kwargs):
            if ".cache" in Path(self).parts:
                raise PermissionError(13, "refused", str(self))
            return real[name](self, *args, **kwargs)

        return call

    if refused == "replace":
        def replace(source, *_args):
            raise PermissionError(13, "refused", str(source))

        monkeypatch.setattr(digest_cache.os, "replace", replace)
    else:
        monkeypatch.setattr(pathlib.Path, refused, refuse(refused))
    monkeypatch.setattr(pathlib.Path, "unlink", refuse("unlink"))
    report, *_ = gate_run(project, cached=True)
    assert "input-changed" not in codes(report)
    assert not cache_of(project).exists()


def test_one_file_under_two_suffixes_has_the_digests_of_each(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Round 1 of #882: what a link leads to was the whole of the entry's name, and whether the
    file's line endings are content is its suffix's to say. The link is stood in for, since
    Windows makes one only for an administrator."""
    real, linked = tmp_path / "raw.txt", tmp_path / "data.csv"
    for path in (real, linked):
        path.write_bytes((b"1,2" + CRLF) * (LARGE // 5 + 1))
        os.utime(path, ns=(LONG_AGO, LONG_AGO))
    leads_to = os.path.realpath
    monkeypatch.setattr(os.path, "realpath", lambda path, **kwargs: leads_to(
        real if Path(path).name == linked.name else path, **kwargs))  # fmt: skip
    read = {path: input_digest(path) for path in (real, linked)}
    assert read[real] != read[linked]
    for order in ((real, linked), (linked, real), (real, linked)):
        with digests_once():
            keep_digests(tmp_path / "build")
            assert {path: input_digest(path) for path in order} == read


def test_a_script_declared_as_an_input_is_read_as_a_script(tmp_path: Path) -> None:
    """Round 1 of #882: the two readings were one in the run, so a script's digest, which says
    what the code is, could be the one the cache kept of it as an input."""
    from manuscript_guard.digests import source_digest

    script = tmp_path / "big.py"
    script.write_bytes(b"# " + b"x" * LARGE + b"\n")
    os.utime(script, ns=(LONG_AGO, LONG_AGO))
    with digests_once():
        keep_digests(tmp_path / "build")
        input_digest(script)
    rewritten_alike(script)
    with digests_once():
        keep_digests(tmp_path / "build")
        kept, now = input_digest(script), source_digest(script)
    assert now == source_digest(script) != kept


def test_a_run_inside_one_that_answers_from_the_cache_reads_the_files(project: Path) -> None:
    """Round 1 of #882. Nobody asked the inner one to answer from it."""
    target = declared(project)
    gate_run(project, cached=True)
    with digests_once():
        keep_digests(project / "build")
        assert "input-changed" not in codes(gate_run(project, cached=True)[0])
        rewritten_alike(target)
        assert "input-changed" in codes(gate_run(project, submission=True)[0])
        assert "input-changed" in codes(gate_run(project)[0])


def test_a_block_inside_another_does_not_give_the_other_s_run_the_cache(tmp_path: Path) -> None:
    path = tmp_path / "a.parquet"
    path.write_bytes(b"\0" * LARGE)
    os.utime(path, ns=(LONG_AGO, LONG_AGO))
    with digests_once():
        with digests_once():
            keep_digests(tmp_path / "build")
        input_digest(path)
    assert not (tmp_path / "build").exists()


def test_what_a_run_read_before_it_was_stopped_is_kept(tmp_path: Path) -> None:
    """The hook's check is stopped at its limit: a study whose inputs take longer than that to
    read would otherwise be read from the start by every session."""
    first, second = tmp_path / "a.parquet", tmp_path / "b.parquet"
    for path in (first, second):
        path.write_bytes(b"\0" * LARGE)
        os.utime(path, ns=(LONG_AGO, LONG_AGO))
    with pytest.raises(RuntimeError), digests_once():
        keep_digests(tmp_path / "build")
        input_digest(first)
        raise RuntimeError
    with pytest.raises(RuntimeError), digests_once():
        keep_digests(tmp_path / "build")
        input_digest(second)
        raise RuntimeError
    assert len(digest_cache.DigestCache.at(tmp_path / "build").before) == 2


def test_a_run_stopped_keeps_what_another_wrote_meanwhile(tmp_path: Path) -> None:
    """Round 2 of #882: it put its own view of the cache in place of a complete one."""
    files = [tmp_path / f"{name}.parquet" for name in "abc"]
    for path in files:
        path.write_bytes(b"\0" * LARGE)
        os.utime(path, ns=(LONG_AGO, LONG_AGO))
    stopped, finished = (digest_cache.DigestCache.at(tmp_path) for _ in range(2))
    for cache, of in ((finished, files), (stopped, files[:1])):
        for path in of:
            cache.keep(path, path.stat(), LONG_AGO + 10**12, ("0" * 64,))
        if cache is finished:
            cache.save()
    assert len(digest_cache.DigestCache.at(tmp_path).before) == 3


def test_many_files_are_not_as_many_writings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Round 2 of #882: each digest kept wrote every one before it again."""
    path = tmp_path / "a.parquet"
    path.write_bytes(b"\0" * LARGE)
    os.utime(path, ns=(LONG_AGO, LONG_AGO))
    written: list[int] = []
    real = digest_cache.DigestCache._write
    monkeypatch.setattr(digest_cache.DigestCache, "_write",
                        lambda self, files: (written.append(len(files)), real(self, files)))
    monkeypatch.setattr(digest_cache, "EVERY", 3600.0)
    cache = digest_cache.DigestCache.at(tmp_path)
    monkeypatch.setattr(digest_cache.DigestCache, "_name", staticmethod(lambda _p: str(len(
        cache.now))))  # fmt: skip
    for _ in range(50):
        cache.keep(path, path.stat(), LONG_AGO + 10**12, ("0" * 64,))
    cache.save()
    assert written == [1, 50]


def test_a_stop_while_the_cache_is_put_in_place_leaves_nothing_beside_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def stop(*_args):
        raise KeyboardInterrupt

    cache = digest_cache.DigestCache.at(tmp_path)
    cache.now["a"] = [1, 2, ["0" * 64]]
    monkeypatch.setattr(digest_cache.os, "replace", stop)
    with pytest.raises(KeyboardInterrupt):
        cache.save()
    assert list((tmp_path / ".cache").iterdir()) == []


def test_a_file_read_as_both_is_read_once_where_the_cache_is_not_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from manuscript_guard import digests

    path = tmp_path / "helpers.py"
    path.write_text("x = 1\n", encoding="utf-8")
    read: list[Path] = []
    real = digests._spellings
    monkeypatch.setattr(digests, "_spellings",
                        lambda one, suffixes: (read.append(one), real(one, suffixes))[1])
    with digests_once():
        input_digest(path), digests.source_digest(path)
    assert len(read) == 1


def test_the_cache_is_where_paths_puts_the_build_folder(project: Path) -> None:
    declared(project)
    paper = project / "paper.yaml"
    paper.write_text(paper.read_text(encoding="utf-8") + "\npaths:\n  build: made\n",
                     encoding="utf-8")  # fmt: skip
    gate_run(project, cached=True)
    assert (project / "made" / digest_cache.PLACE).is_file()
    assert not cache_of(project).exists()


def test_a_script_and_a_lockfile_are_never_answered_from_the_cache(tmp_path: Path) -> None:
    """Their digests say what the code is, and they are small: only a declared input is kept."""
    from manuscript_guard.digests import lockfile_digest, source_digest

    script = tmp_path / "big.py"
    lock = tmp_path / "uv.lock"
    for path in (script, lock):
        path.write_bytes(b"# " + b"x" * LARGE + b"\n")
        os.utime(path, ns=(LONG_AGO, LONG_AGO))
    with digests_once():
        keep_digests(tmp_path / "build")
        source_digest(script), lockfile_digest(lock)
    assert not (tmp_path / "build").exists()


def test_the_digests_kept_are_those_a_reading_gives(tmp_path: Path) -> None:
    """Every spelling of a text file, and the bytes of any other, in the order the emitter
    takes them, so that an answer from the cache is the answer of a reading."""
    from manuscript_guard.digests import _TEXT_SUFFIXES, _spellings

    files = [tmp_path / "a.csv", tmp_path / "a.parquet"]
    for path in files:
        path.write_bytes(b"1,2\r\n" * (LARGE // 5 + 1))
        os.utime(path, ns=(LONG_AGO, LONG_AGO))
    read = {path: input_digest(path) for path in files}
    for _ in range(2):
        with digests_once():
            keep_digests(tmp_path / "build")
            assert {path: input_digest(path) for path in files} == read
    kept = json.loads((tmp_path / "build" / digest_cache.PLACE).read_text(encoding="utf-8"))
    assert sorted(tuple(entry[2]) for entry in kept["files"].values()) == sorted(
        tuple(_spellings(path, _TEXT_SUFFIXES)) for path in files)  # fmt: skip
    assert [len(entry[2]) for _name, entry in sorted(kept["files"].items())] == [4, 1]
