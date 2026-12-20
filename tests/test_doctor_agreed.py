"""What a person picks of `doctor`'s plan (`--only`), and the yes the desktop app gives for them
(`--agreed`): tied to the plan they were shown, and taken only in a command `serve` runs.

Nothing here runs a package manager, opens a connection or installs anything: the machine is
the test's own, and `install._ran`, which starts each program, is replaced by a recorder.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from manuscript_guard import doctor, streams
from manuscript_guard.cli import main
from manuscript_guard.contracts._schema import load_schema
from manuscript_guard.doctor import choosing, planning, probe, versions
from manuscript_guard.doctor import install as installing

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_doctor import _machine, _seen  # noqa: E402

NOWHERE = planning.Project()
OLD_GIT = versions.Version("git", versions.OUTDATED, "2.45 here, 2.56 there",
                           prefix=versions.WINGET_UPGRADE, names=("Git.Git",))  # fmt: skip
OLD_ENGINE = versions.Version(versions.OWN, versions.OUTDATED, "an older one",
                              commands=(("python", "-m", "pip", "install", "-U", "it"),))


@pytest.fixture
def started(tmp_path, monkeypatch) -> list[list[str]]:
    """A Windows machine with pandoc and an old git, whose own engine is out of date too: each
    command `--install` would run is recorded here, and none is run."""
    machine = _machine(tmp_path, programs={"pandoc": "/bin/pandoc", "git": "/bin/git",
                                           "winget": "w"}, system=probe.WINDOWS,
                       answers={"pandoc": "pandoc 3.14", "git": "git version 2.45.2"})
    monkeypatch.setattr(doctor, "here", lambda: machine)
    monkeypatch.setattr(versions, "check", lambda *_args, **_kwargs: {
        "git": OLD_GIT, versions.OWN: OLD_ENGINE})  # fmt: skip
    ran: list[list[str]] = []
    monkeypatch.setattr(installing, "_ran", lambda argv, *_rest: ran.append(list(argv)) or True)
    monkeypatch.setattr(streams, "_job", False)
    return ran


@pytest.fixture
def job(monkeypatch):
    """Run a command as `serve` runs one."""

    def as_a_job(*line: str) -> int:
        monkeypatch.setenv(streams.JOB, "1")
        return main(list(line))

    return as_a_job


def _read(capsys) -> dict:
    said = json.loads(capsys.readouterr().out)
    Draft202012Validator(load_schema("doctor")).validate(said)
    return said


# ---------------------------------------------------------------- picking


def test_a_piece_picked_is_planned_alone_whether_or_not_it_is_needed() -> None:
    seen = _seen(poppler=probe.MISSING, pandoc=probe.MISSING, model=probe.MISSING)
    winget = {"winget": "w"}.get
    latest = {"git": OLD_GIT}
    made = planning.plan(seen, NOWHERE, probe.WINDOWS, winget, latest, only=("poppler",))
    assert (made.installs, made.updates, made.better_bibtex) == (("poppler",), (), False)
    assert "oschwartz10612.Poppler" in made.line and "Pandoc" not in made.line
    optional = planning.plan(seen, NOWHERE, probe.WINDOWS, winget, latest, only=("model",))
    assert optional.installs == ("model",), "an optional one the person names is installed"
    update = planning.plan(seen, NOWHERE, probe.WINDOWS, winget, latest, only=("git",))
    assert update.updated == ("git",)


def test_json_offers_each_thing_doctor_can_do_with_what_it_would_run(
    started, tmp_path, capsys
) -> None:
    main(["doctor", str(tmp_path), "--json"])
    said = _read(capsys)
    offered = {choice["key"]: choice for choice in said["plan"]["choices"]}
    assert (offered["zotero"]["does"], offered["zotero"]["in_plan"]) == ("install", True)
    assert (offered["git"]["does"], offered["git"]["in_plan"]) == ("update", True)
    assert (offered["model"]["does"], offered["model"]["in_plan"]) == ("install", False)
    assert "pandoc" not in offered, "it is there and up to date"
    assert "connector" not in offered, "only the person can install it"
    for key, choice in offered.items():
        main(["doctor", str(tmp_path), "--json", "--only", key])
        alone = _read(capsys)["plan"]
        assert alone["only"] == [key]
        ran = [f"run: {' '.join(argv)}" for argv in alone["commands"]]
        ran += [f"update: {' '.join(argv)}" for argv in alone["updates"]]
        assert choice["actions"][: len(ran)] == ran


def test_the_text_gives_the_command_that_installs_what_was_picked(
    started, tmp_path, capsys
) -> None:
    main(["doctor", str(tmp_path), "--only", "poppler", "--only", "git"])
    assert "doctor --install --only poppler --only git`" in capsys.readouterr().out


def test_a_key_it_does_not_know_is_refused_with_those_it_takes(started, tmp_path, capsys) -> None:
    assert main(["doctor", str(tmp_path), "--only", "pandok"]) == 2
    said = capsys.readouterr().err
    assert "pandok" in said and "pandoc" in said and versions.OWN in said


# ---------------------------------------------------------------- what stands for a plan


def test_a_fingerprint_stands_for_all_that_would_run_and_nothing_else() -> None:
    base = {"system": probe.WINDOWS, "manager": "winget", "commands": (("winget", "a"),)}
    stands = choosing.fingerprint(planning.Plan(**base))
    assert stands == choosing.fingerprint(planning.Plan(**base, by_hand=(("connector", "x"),)))
    others = [planning.Plan(**{**base, "commands": (("winget", "b"),)}),
              planning.Plan(**base, updates=(("winget", "a"),)),
              planning.Plan(**base, r_code="install.packages('digest')"),
              planning.Plan(**base, better_bibtex=True)]  # fmt: skip
    assert len({stands, *map(choosing.fingerprint, others)}) == 5
    assert choosing.fingerprint(planning.Plan(probe.WINDOWS, "winget")) is None


# ---------------------------------------------------------------- the yes


def test_the_yes_an_app_gives_installs_what_the_person_was_shown(
    started, job, tmp_path, capsys
) -> None:
    job("doctor", str(tmp_path), "--json", "--only", "poppler", "--only", "git")
    shown = _read(capsys)["plan"]
    assert started == [], "asking installs nothing"
    assert job("doctor", str(tmp_path), "--install", "--only", "poppler", "--only", "git",
               "--agreed", shown["fingerprint"]) == 0  # fmt: skip
    assert started == [*shown["commands"], *shown["updates"]]
    assert "Type yes" not in capsys.readouterr().out


@pytest.mark.parametrize("picked", [(), ("--only", "poppler", "--only", "zotero")],
                         ids=["everything", "one more"])  # fmt: skip
def test_a_yes_to_one_plan_is_no_yes_to_another(started, job, tmp_path, capsys, picked) -> None:
    job("doctor", str(tmp_path), "--json", "--only", "poppler")
    stands = _read(capsys)["plan"]["fingerprint"]
    assert job("doctor", str(tmp_path), "--install", *picked, "--agreed", stands) == 2
    assert started == []
    assert "not what was agreed to" in capsys.readouterr().err


def test_at_a_terminal_the_yes_is_typed_and_a_fingerprint_is_refused(
    started, tmp_path, capsys
) -> None:
    main(["doctor", str(tmp_path), "--json", "--only", "poppler"])
    stands = _read(capsys)["plan"]["fingerprint"]
    assert main(["doctor", str(tmp_path), "--install", "--only", "poppler",
                 "--agreed", stands]) == 2  # fmt: skip
    assert started == []
    assert "asks you to type yes" in capsys.readouterr().err


def test_an_app_that_gives_no_yes_is_told_how(started, job, tmp_path, capsys) -> None:
    assert job("doctor", str(tmp_path), "--install") == 2
    assert started == []
    assert "--agreed" in capsys.readouterr().err


def test_an_app_is_never_offered_its_own_engine(started, job, tmp_path, capsys) -> None:
    """The app's engine arrives with the app's own signed release (Basile, 2026-12-17); at a
    terminal doctor updates it."""
    job("doctor", str(tmp_path), "--json")
    plan = _read(capsys)["plan"]
    assert versions.OWN not in [choice["key"] for choice in plan["choices"]]
    assert plan["updated"] == ["git"]
    assert job("doctor", str(tmp_path), "--json", "--only", versions.OWN) == 2
    capsys.readouterr()
    main(["doctor", str(tmp_path), "--json"])
    assert _read(capsys)["plan"]["updated"] == ["git", versions.OWN]
