"""The VS Code extension's manifest and its version (docs/editor.md, A4).

The extension starts `manuscript-guard lsp` and does nothing the server can do, so the server's
tests hold the guarantees. What is held here is what the extension declares: that a workspace
cannot name the program it runs, that it does not run where the workspace is not trusted, its
licence, the settings and commands the server and the documentation name, and its version,
which is the toolkit release in which `editors/vscode` last changed (Basile, 2026-12-16), held
as `tests/test_r_package.py` holds the R package's. CI's `vscode-extension` job compiles it and
packages the `.vsix`.
"""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
EXTENSION = REPO / "editors" / "vscode"


@pytest.fixture(scope="module")
def tool():
    spec = importlib.util.spec_from_file_location("r_version", REPO / "tools" / "r_version.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def manifest() -> dict:
    return json.loads((EXTENSION / "package.json").read_text(encoding="utf-8"))


def _source() -> str:
    return "\n".join(path.read_text(encoding="utf-8") for path in (EXTENSION / "src").glob("*.ts"))


# ------------------------------------------------------------------------------ what it declares


def test_a_workspace_s_settings_cannot_set_the_program(manifest: dict) -> None:
    """A cloned repository's `.vscode/settings.json` would otherwise set the program. The Python
    environment chosen may still be one the workspace holds (Known gaps; round 1 of #1141)."""
    command = manifest["contributes"]["configuration"]["properties"]["manuscriptGuard.command"]
    assert command["scope"] == "machine"


def test_the_extension_does_not_run_in_an_untrusted_or_a_virtual_workspace(manifest: dict) -> None:
    """The check runs git in the project's folder, and its configuration can name a program."""
    assert manifest["capabilities"]["untrustedWorkspaces"]["supported"] is False
    assert manifest["capabilities"]["virtualWorkspaces"] is False


def test_the_extension_is_mit_licensed_as_the_toolkit_is(manifest: dict) -> None:
    assert manifest["license"] == "MIT"
    assert (EXTENSION / "LICENSE").read_bytes() == (REPO / "LICENSE").read_bytes()


def test_its_settings_are_the_ones_the_server_and_the_page_name(manifest: dict) -> None:
    from manuscript_guard.editor import server

    settings = set(manifest["contributes"]["configuration"]["properties"])
    assert settings == {f"{server.SECTION}.command", f"{server.SECTION}.checkWhileTyping",
                        f"{server.SECTION}.trace.server"}  # fmt: skip
    readme = (EXTENSION / "README.md").read_text(encoding="utf-8")
    assert all(f"`{name}`" in readme for name in settings)
    assert f'const SECTION = "{server.SECTION}"' in _source()
    assert f'const CHECK = "{server.CHECK}"' in _source()


def test_each_command_it_declares_is_one_it_registers(manifest: dict) -> None:
    declared = {one["command"] for one in manifest["contributes"]["commands"]}
    registered = set(re.findall(r'registerCommand\("([^"]+)"', _source()))
    assert declared == registered == {"manuscriptGuard.checkNow", "manuscriptGuard.restart"}


def test_the_install_offered_is_the_extra_the_server_needs() -> None:
    from manuscript_guard import cli_editor

    assert f'export const EXTRA = "{cli_editor.EXTRA}";' in _source()
    assert f'const INSTALL_WITH = "{cli_editor.INSTALL_WITH}";' in _source()


def test_what_it_runs_is_compiled_from_its_source(manifest: dict) -> None:
    assert manifest["main"] == "./out/extension.js"
    assert (EXTENSION / "src" / "extension.ts").is_file()
    ignored = (EXTENSION / ".vscodeignore").read_text(encoding="utf-8").split()
    assert {"src/**", "test/**"} <= set(ignored) and "out/**" not in ignored
    assert manifest["scripts"]["test"].startswith("node --test")


# ------------------------------------------------------------------------------------ its version


def test_the_manifest_the_lockfile_and_the_record_carry_one_version(tool) -> None:
    held = tool.extension_record()
    written = tool.extension_written()
    assert {number for numbers in written.values() for number in numbers} == {held["version"]}
    assert set(held) <= {"schema", "version", "sha256", "waiting"}
    assert held["schema"] == tool.EXTENSION_SCHEMA


def test_the_extension_is_the_one_released_or_is_recorded_as_waiting(tool) -> None:
    held, now = tool.extension_record(), tool.extension_digest()
    assert now == held.get("waiting", held["sha256"]), (
        "editors/vscode has changed: run `python tools/r_version.py`, and say in the pull "
        "request that the next release raises the extension's version"
    )
    assert held.get("waiting") != held["sha256"]


def test_a_release_raises_the_extension_s_version_where_it_changed(tool) -> None:
    """A change that raises the toolkit's version leaves no change of the extension waiting:
    `python tools/r_version.py raise`, once the four version lines are written. A branch behind
    its base has the older number, and releases nothing."""
    from manuscript_guard import __version__, r_package

    before = tool.toolkit_at_base()
    if before is None:
        pytest.skip("the commit this change is made on is not here")
    raised = r_package.number(before) < r_package.number(__version__)
    assert not (raised and "waiting" in tool.extension_record()), (
        "this release leaves a change of editors/vscode waiting: run "
        "`python tools/r_version.py raise`"
    )


def test_every_file_of_the_extension_is_in_the_digest(tool) -> None:
    """What vsce packages, but for what the compiler writes, is in the digest. The extension's
    tests are not packaged, and a change to them alone releases nothing."""
    kept = {path.relative_to(EXTENSION).as_posix() for path in tool._extension_files()}
    ignored = {".gitignore", ".vscodeignore"}
    made = {"node_modules", "out", "test"}
    present = {path.relative_to(EXTENSION).as_posix() for path in EXTENSION.rglob("*")
               if path.is_file() and not made & set(path.relative_to(EXTENSION).parts)
               and not path.name.endswith(".vsix")}  # fmt: skip
    assert present - ignored <= kept


@pytest.fixture
def copied(tool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """The tool over a copy of the extension and its record, released as 0.1.0, nothing
    waiting."""
    folder = tmp_path / "editors" / "vscode"
    shutil.copytree(EXTENSION, folder, ignore=shutil.ignore_patterns("node_modules", "out"))
    (tmp_path / "src" / "manuscript_guard" / "data").mkdir(parents=True)
    monkeypatch.setattr(tool, "REPO", tmp_path)
    monkeypatch.setattr(tool, "at_base", lambda _path: None)
    for name in tool.EXTENSION_PLACES:
        path = folder / name
        text = tool.NAMED.sub(lambda found: f"{found[1]}0.1.0{found[3]}", tool._text(path))
        path.write_text(text, encoding="utf-8", newline="")
    tool._write_extension({"schema": tool.EXTENSION_SCHEMA, "version": "0.1.0",
                           "sha256": tool.extension_digest()})  # fmt: skip
    return tool


def _changed(tool) -> None:
    path = tool.extension() / "src" / "extension.ts"
    path.write_bytes(path.read_bytes() + b"\n// a change\n")


def _numbers(tool) -> set[str]:
    return {number for numbers in tool.extension_written().values() for number in numbers}


def test_a_change_is_recorded_as_waiting_and_raised_at_the_release(copied) -> None:
    assert "as it should be" in copied.note_extension()
    _changed(copied)
    assert "recorded as changed" in copied.note_extension()
    assert copied.extension_record()["waiting"] == copied.extension_digest()
    assert _numbers(copied) == {"0.1.0"}
    assert "is now 9.9.9" in copied.raise_extension("9.9.9")
    assert copied.extension_record() == {"schema": copied.EXTENSION_SCHEMA, "version": "9.9.9",
                                         "sha256": copied.extension_digest()}  # fmt: skip
    assert _numbers(copied) == {"9.9.9"}


def test_a_release_moves_nothing_where_the_extension_did_not_change(copied) -> None:
    before = copied.extension_record_path().read_bytes()
    assert "its version stays" in copied.raise_extension("9.9.9")
    assert copied.extension_record_path().read_bytes() == before
    assert _numbers(copied) == {"0.1.0"}


def test_a_change_taken_back_is_no_longer_waiting(copied) -> None:
    path = copied.extension() / "src" / "extension.ts"
    before = path.read_bytes()
    _changed(copied)
    copied.note_extension()
    path.write_bytes(before)
    assert "is what 0.1.0 was released with" in copied.note_extension()
    assert "waiting" not in copied.extension_record()


def test_the_digest_leaves_out_line_endings_and_the_version_itself(copied) -> None:
    before = copied.extension_digest()
    path = copied.extension() / "package.json"
    path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    copied.raise_extension("9.9.9")  # nothing changed: nothing moves
    text = copied.NAMED.sub(lambda found: f"{found[1]}5.5.5{found[3]}", copied._text(path))
    path.write_text(text, encoding="utf-8", newline="")
    assert copied.extension_digest() == before


def test_a_bump_that_raised_already_raises_again(copied, monkeypatch: pytest.MonkeyPatch) -> None:
    """Another release took the number this branch raised to: the raise writes the new one."""
    _changed(copied)
    copied.raise_extension("9.9.8")
    monkeypatch.setattr(copied, "at_base", lambda _path: json.dumps({"version": "0.1.0"}))
    assert "is now 9.9.9" in copied.raise_extension("9.9.9")
    assert _numbers(copied) == {"9.9.9"}


def test_a_release_the_tool_refuses_moves_nothing_of_the_extension(
    copied, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """`main(["raise"])` refuses a number that is not a new release before anything moves,
    the extension's number included."""
    _changed(copied)
    monkeypatch.setattr(copied, "toolkit", lambda: "9.9.9")
    monkeypatch.setattr(copied, "toolkit_at_base", lambda: "9.9.9")
    monkeypatch.setattr(copied, "merging", lambda: False)
    assert copied.main(["raise"]) == 1
    assert "nothing is raised" in capsys.readouterr().err
    assert _numbers(copied) == {"0.1.0"}


def test_the_lockfile_s_two_places_are_the_root_package_s(tool) -> None:
    """No dependency has the extension's name, so the number is written where npm writes it."""
    lock = json.loads((EXTENSION / "package-lock.json").read_text(encoding="utf-8"))
    held = tool.extension_record()["version"]
    assert lock["version"] == lock["packages"][""]["version"] == held
