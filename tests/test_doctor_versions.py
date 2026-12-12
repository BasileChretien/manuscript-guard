"""`manuscript-guard doctor` on versions: which programs have a newer version, as each package
manager says, the commands that update them, and what `--install` does with them after the
yes.

Every test hands in its own machine and its own answers for winget, Homebrew, apt, uv, pip,
R, `claude` and GitHub. Nothing here runs a real program, opens a connection or updates
anything.
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
import zipfile
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from manuscript_guard import doctor
from manuscript_guard.cli import main
from manuscript_guard.contracts._schema import load_schema
from manuscript_guard.doctor import install as installing
from manuscript_guard.doctor import planning, probe, say, versions
from manuscript_guard.doctor.planning import Project
from manuscript_guard.doctor.probe import FOUND, MISSING, Seen
from manuscript_guard.lookup.http import Response

#: `winget upgrade` as winget 1.30 prints it on a Japanese Windows, cut to four rows.
WINGET_TABLE = (
    "\r-\r\\\r名前                         ID                     バージョン  利用可能\r\n"
    "-------------------------------------------------------------------------\r\n"
    "Git                          Git.Git                2.45.2      2.56.1.2\r\n"
    "Pandoc 3.9.0.2               JohnMacFarlane.Pandoc  3.9.0.2     3.14\r\n"
    "Microsoft Edge               Microsoft.Edge         < 143.0     143.1\r\n"
    "R for Windows 4.6.1          RProject.R             4.6.1       4.6.2\r\n"
    "4 アップグレードを利用できます。\r\n"
)


class Answers:
    """A `subprocess.run` that answers each command by the longest prefix of it in the table,
    `(exit code, standard output)`, and records every call and its environment."""

    def __init__(self, table: dict[tuple[str, ...], tuple[int, str]] | None = None, *,
                 raises: dict[tuple[str, ...], Exception] | None = None):
        self.table = table or {}
        self.raises = raises or {}
        self.calls: list[list[str]] = []
        self.envs: list[dict | None] = []
        # `versions.check` asks its questions side by side: a call and its environment are
        # kept together, at the same place in both lists.
        self._lock = threading.Lock()

    def __call__(self, argv, **kwargs):
        assert "timeout" in kwargs, f"{argv[0]} was run without a time limit"
        with self._lock:
            self.calls.append(list(argv))
            self.envs.append(kwargs.get("env"))
        for prefix, exc in self.raises.items():
            if tuple(argv[:len(prefix)]) == prefix:
                raise exc
        matches = [prefix for prefix in self.table if tuple(argv[:len(prefix)]) == prefix]
        code, said = self.table[max(matches, key=len)] if matches else (0, "")
        return subprocess.CompletedProcess(argv, code, stdout=said, stderr="")


def _machine(tmp_path: Path, *, system=probe.WINDOWS, programs=(), run=None, release=None,
             own=None, env=None) -> probe.Machine:
    found = {name: f"/bin/{name}" for name in programs}
    return probe.Machine(system=system, which=found.get, run=run or Answers(),
                         env=dict(env or {}), home=tmp_path / "home",
                         exists=lambda path: Path(path).exists(), zotero_ping=lambda: False,
                         release=release, own=own)  # fmt: skip


def _seen(*found: str) -> dict[str, Seen]:
    seen = {piece.key: Seen(piece.key, MISSING, "not here") for piece in doctor.PIECES}
    for key in found:
        seen[key] = Seen(key, FOUND, "here", path=f"/bin/{key}")
    return seen


# ---------------------------------------------------------------------------- the readings


def test_winget_s_table_is_read_by_the_id_whatever_the_language_of_its_headings() -> None:
    read = versions.winget_outdated(0, WINGET_TABLE, ["johnmacfarlane.pandoc", "Microsoft.Edge",
                                                      "Posit.Quarto"])  # fmt: skip
    assert read == {"johnmacfarlane.pandoc": ("3.9.0.2", "3.14"),
                    "Microsoft.Edge": ("< 143.0", "143.1")}


def test_an_id_winget_cut_is_not_read_as_having_nothing_newer(tmp_path) -> None:
    """Round 1 of the review of #1068, point 2: a cut row cannot say what it holds."""
    cut = WINGET_TABLE.replace("JohnMacFarlane.Pandoc  3.9.0.2", "JohnMacFarlane.Pa" + chr(0x2026)
                               + "  3.9.0.2")  # fmt: skip
    read = versions.winget_outdated(0, cut, ["JohnMacFarlane.Pandoc", "Git.Git", "Posit.Quarto"])
    assert read == {"JohnMacFarlane.Pandoc": (versions.CUT, versions.CUT),
                    "Git.Git": ("2.45.2", "2.56.1.2")}
    machine = _machine(tmp_path, programs=("winget",),
                       run=Answers({("winget", "upgrade"): (0, cut)}))
    found = versions.check(machine, _seen("pandoc", "git", "quarto"))
    assert found["pandoc"].state == versions.UNCHECKED and "cut its id" in found["pandoc"].said
    assert found["quarto"].state == versions.CURRENT
    assert versions.update_commands(found.values()) == ((*versions.WINGET_UPGRADE, "Git.Git"),)
    wanted = ["JohnMacFarlane.Pandoc", "Git.Git"]
    dots = WINGET_TABLE.replace("JohnMacFarlane.Pandoc  3.9.0.2", "JohnMacFarlane...  3.9.0.2")
    assert versions.winget_outdated(0, dots, wanted)["JohnMacFarlane.Pandoc"] == (
        versions.CUT, versions.CUT), "three dots mark a cut too"
    short = WINGET_TABLE.replace("JohnMacFarlane.Pandoc  3.9.0.2", "Jo" + chr(0x2026) + "  3.9.0.2")
    assert "JohnMacFarlane.Pandoc" not in versions.winget_outdated(0, short, wanted), "too short"
    bare = WINGET_TABLE.replace("JohnMacFarlane.Pandoc  3.9.0.2", "JohnMacFarlane.Pa  3.9.0.2")
    assert "JohnMacFarlane.Pandoc" not in versions.winget_outdated(0, bare, wanted), "no mark"


def test_winget_with_no_table_has_nothing_newer_only_where_it_says_it_is_done() -> None:
    assert versions.winget_outdated(0, "No upgrades.\n", ["Git.Git"]) == {}
    assert versions.winget_outdated(versions.NO_UPGRADE[0], "", ["Git.Git"]) == {}
    assert versions.winget_outdated(versions.NO_UPGRADE[1], "", ["Git.Git"]) == {}
    assert versions.winget_outdated(1, "Failed to update the source.\n", ["Git.Git"]) is None


def test_homebrew_apt_uv_pip_and_r_are_read_as_each_prints() -> None:
    brew = json.dumps({"formulae": [{"name": "pandoc", "installed_versions": ["3.1", "3.2"],
                                     "current_version": "3.14"}],
                       "casks": [{"name": "zotero", "installed_versions": ["7.0"],
                                  "current_version": "7.1"}]})  # fmt: skip
    assert versions.brew_outdated(brew) == {"pandoc": ("3.2", "3.14"), "zotero": ("7.0", "7.1")}
    assert versions.brew_outdated("Error: not JSON") is None
    bare = json.dumps({"formulae": [{"name": "pandoc", "current_version": "3.14"}]})
    assert versions.brew_outdated(bare)["pandoc"][0] != versions.CUT, "an unknown is no cut"

    apt = ("Listing...\npandoc/noble-updates 3.1.3-1ubuntu0.1 amd64 "
           "[upgradable from: 3.1.3-1]\n")  # fmt: skip
    assert versions.apt_outdated(apt) == {"pandoc": ("3.1.3-1", "3.1.3-1ubuntu0.1")}
    uv = "zotero-mcp-server v0.13.1 [latest: 0.18.0]\n- zotero-mcp\nruff v0.9.1\n- ruff\n"
    assert versions.uv_tools(uv) == {"zotero-mcp-server": ("0.13.1", "0.18.0"),
                                     "ruff": ("0.9.1", None)}
    pip = "manuscript-guard (0.2.547)\nAvailable versions: 0.2.547\n  INSTALLED: 0.2.540\n" \
          "  LATEST:    0.2.547\n"
    assert versions.pip_latest(pip) == "0.2.547"
    assert versions.pip_latest("manuscript-guard (0.2.547)\n") == "0.2.547"
    assert versions.r_outdated("MG_OLD jsonlite 1.8.0 1.9.1 \nMG_DONE\n") == {
        "jsonlite": ("1.8.0", "1.9.1")}
    assert versions.r_outdated("MG_OLD jsonlite 1.8.0 1.9.1\n") is None
    assert versions.r_outdated("MG_OLD Matrix 1.6 1.7\nMG_DONE\n") == {}, "only the two asked"


def test_a_brew_row_that_names_no_installed_version_says_so(tmp_path) -> None:
    said = json.dumps({"formulae": [{"name": "pandoc", "current_version": "3.14"}]})
    run = Answers({("brew", "outdated"): (0, said)})
    pandoc = versions.check(_machine(tmp_path, system=probe.MACOS, programs=("brew",), run=run),
                            _seen("pandoc"))["pandoc"]  # fmt: skip
    assert pandoc.state == versions.OUTDATED
    assert pandoc.said == "brew has 3.14, and does not say which version is installed"
    # One with a version beside one without (round 4 of the review of #1068).
    assert versions._brew_said("brew", {"pandoc": ("3.2", "3.14"), "pandoc-crossref": (
        "?", "0.3.20")}, "3.2, ?", "3.14, 0.3.20") == (
        "3.2 installed, and brew does not say which version of pandoc-crossref is; brew has "
        "3.14, 0.3.20")


# ---------------------------------------------------------------------------- the managers


def test_winget_updates_each_outdated_program_by_a_command_of_its_own_and_the_rest_are_current(
        tmp_path) -> None:  # fmt: skip
    """One id winget finds no single copy of stops a command of several (0x8A150067)."""
    run = Answers({("winget", "upgrade"): (0, WINGET_TABLE)})
    machine = _machine(tmp_path, programs=("winget",), run=run)
    found = versions.check(machine, _seen("pandoc", "git", "quarto"))
    assert found["pandoc"].state == found["git"].state == versions.OUTDATED
    assert (found["pandoc"].installed, found["pandoc"].latest) == ("3.9.0.2", "3.14")
    assert found["quarto"].state == versions.CURRENT
    assert "zotero" not in found, "a program not found is not asked about"
    assert versions.update_commands(found.values()) == (
        (*versions.WINGET_UPGRADE, "JohnMacFarlane.Pandoc"), (*versions.WINGET_UPGRADE, "Git.Git"))
    assert sum(call[:2] == ["winget", "upgrade"] for call in run.calls) == 1
    seen = _seen("pandoc", "git", "quarto")
    planned = planning.plan(seen, Project(), probe.WINDOWS, machine.which, found)
    assert planned.update_lines == (f"{' '.join(versions.WINGET_UPGRADE)} JohnMacFarlane.Pandoc",
                                    f"{' '.join(versions.WINGET_UPGRADE)} Git.Git")
    out = say.text(seen, Project(), planned, found)
    assert "To update what is out of date, run these, a line each:" in out, "no && (round 2)"
    assert "&&" not in out.split("To update what is out of date")[1]


def test_a_manager_absent_slow_or_failing_leaves_each_program_not_checked(tmp_path) -> None:
    absent = versions.check(_machine(tmp_path), _seen("pandoc"))
    assert absent["pandoc"].state == versions.UNCHECKED
    assert "winget is not installed" in absent["pandoc"].said
    slow = Answers(raises={("winget",): subprocess.TimeoutExpired("winget", 120)})
    timed = versions.check(_machine(tmp_path, programs=("winget",), run=slow), _seen("pandoc"))
    assert timed["pandoc"].state == versions.UNCHECKED and "120 seconds" in timed["pandoc"].said
    failed = Answers({("winget", "upgrade"): (1, "Failed to update the source.")})
    said = versions.check(_machine(tmp_path, programs=("winget",), run=failed), _seen("pandoc"))
    assert said["pandoc"].state == versions.UNCHECKED
    assert versions.update_commands(said.values()) == ()


def test_apt_is_read_in_the_c_locale_and_its_update_asks_for_sudo(tmp_path) -> None:
    run = Answers({("apt", "list"): (0, "pandoc/noble 3.1.3-2 amd64 [upgradable from: 3.1.3-1]\n")})
    machine = _machine(tmp_path, system=probe.LINUX, programs=("apt-get",), run=run,
                       env={"LANG": "ja_JP.UTF-8"})  # fmt: skip
    found = versions.check(machine, _seen("pandoc", "git"))
    assert found["pandoc"].state == versions.OUTDATED and found["pandoc"].admin
    assert found["git"].state == versions.CURRENT
    assert run.envs[run.calls.index(["apt", "list", "--upgradable"])]["LC_ALL"] == "C"
    assert versions.update_commands(found.values()) == (
        ("sudo", "apt-get", "install", "--only-upgrade", "-y", "pandoc"),)


def test_homebrew_updates_formulae_and_casks_each_by_its_own_command(tmp_path) -> None:
    said = json.dumps({"formulae": [{"name": "pandoc", "installed_versions": ["3.1"],
                                     "current_version": "3.14"}],
                       "casks": [{"name": "zotero", "installed_versions": ["7.0"],
                                  "current_version": "7.1"}]})  # fmt: skip
    run = Answers({("brew", "outdated"): (0, said)})
    found = versions.check(_machine(tmp_path, system=probe.MACOS, programs=("brew",), run=run),
                           _seen("pandoc", "zotero"))  # fmt: skip
    assert versions.update_commands(found.values()) == (
        ("brew", "upgrade", "pandoc"), ("brew", "upgrade", "--cask", "zotero"))
    quiet = Answers({("brew", "outdated"): (0, json.dumps({"formulae": [], "casks": []}))})
    level = versions.check(_machine(tmp_path, system=probe.MACOS, programs=("brew",), run=quiet),
                           _seen("pandoc", "zotero"))  # fmt: skip
    assert level["pandoc"].said == "brew has no newer version"
    assert "a cask that updates itself" in level["zotero"].said, "brew leaves those out"


# ---------------------------------------------------------------------------- uv, pip, R, GitHub


def test_the_zotero_mcp_server_is_updated_by_uv_where_uv_installed_it(tmp_path) -> None:
    run = Answers({("uv", "tool", "list"): (0, "zotero-mcp-server v0.13.1\n- zotero-mcp\n"),
                   ("uv", "tool", "list", "--outdated"):
                       (0, "zotero-mcp-server v0.13.1 [latest: 0.18.0]\n- zotero-mcp\n")})
    found = versions.check(_machine(tmp_path, programs=("uv",), run=run), _seen("zotero-mcp"))
    mcp = found["zotero-mcp"]
    assert (mcp.state, mcp.installed, mcp.latest) == (versions.OUTDATED, "0.13.1", "0.18.0")
    assert versions.update_commands([mcp]) == (("uv", "tool", "upgrade", "zotero-mcp-server"),)
    elsewhere = versions.check(_machine(tmp_path), _seen("zotero-mcp"))["zotero-mcp"]
    assert elsewhere.state == versions.UNCHECKED and "uv tool install" in elsewhere.said


def test_manuscript_guard_itself_is_updated_as_it_was_installed(tmp_path) -> None:
    pip = Answers({("python", "-m", "pip", "index"): (0, "manuscript-guard (0.2.547)\n"
                                                         "  LATEST:    0.2.547\n")})
    mine = versions.Own("0.2.540", versions.PIP, "python")
    found = versions.check(_machine(tmp_path, run=pip, own=lambda: mine), _seen())
    assert found[versions.OWN].state == versions.OUTDATED
    assert versions.update_commands(found.values()) == (
        ("python", "-m", "pip", "install", "--upgrade", "manuscript-guard"),)
    spaced = planning.plan(_seen(), Project(), probe.WINDOWS, {}.get, {
        versions.OWN: versions.Version(versions.OWN, versions.OUTDATED, "old", commands=(
            ("C:/Program Files/Python/python.exe", "-m", "pip", "install", "--upgrade",
             "manuscript-guard"),))})  # fmt: skip
    # PowerShell reads a line that opens with a quoted word as text; `&` runs it, in 5.1 and 7
    # alike, where cmd and sh take the quotes alone (round 3 of the review of #1068).
    assert spaced.update_lines == (
        '& "C:/Program Files/Python/python.exe" -m pip install --upgrade manuscript-guard',)
    assert spaced.for_powershell
    shown = say.text(_seen(), Project(), spaced, {})
    assert "(A line that starts with & is written for PowerShell" in shown
    assert "in cmd or Git Bash, leave out that & and the space after it" in " ".join(
        shown.split())
    # PowerShell reads ' and & as more than a word, space or none (round 4).
    oneil = planning.plan(_seen(), Project(), probe.WINDOWS, {}.get, {
        versions.OWN: versions.Version(versions.OWN, versions.OUTDATED, "old", commands=(
            ("C:/Users/O'Neil/Python/python.exe", "-m", "pip", "install", "--upgrade",
             "manuscript-guard"),))})  # fmt: skip
    assert oneil.update_lines == (
        '& "C:/Users/O\'Neil/Python/python.exe" -m pip install --upgrade manuscript-guard',)
    # Git Bash drops a backslash from a word not in quotes, and sys.executable on Windows is
    # written with them (round 5).
    back = chr(92).join(("C:", "Python312", "python.exe"))
    usual = planning.plan(_seen(), Project(), probe.WINDOWS, {}.get, {
        versions.OWN: versions.Version(versions.OWN, versions.OUTDATED, "old", commands=(
            (back, "-m", "pip", "install", "--upgrade", "manuscript-guard"),))})  # fmt: skip
    assert usual.update_lines == (f'& "{back}" -m pip install --upgrade manuscript-guard',)
    elsewhere = planning.plan(_seen(), Project(), probe.LINUX, {}.get, {
        versions.OWN: versions.Version(versions.OWN, versions.OUTDATED, "old", commands=(
            ("/opt/my python/bin/python", "-m", "pip", "install", "--upgrade",
             "manuscript-guard"),))})  # fmt: skip
    assert elsewhere.update_lines == (
        '"/opt/my python/bin/python" -m pip install --upgrade manuscript-guard',)
    assert not elsewhere.for_powershell
    assert "PowerShell" not in say.text(_seen(), Project(), elsewhere, {})
    current = versions.check(_machine(tmp_path, run=pip, own=lambda: versions.Own(
        "0.2.547", versions.PIP, "python")), _seen())  # fmt: skip
    assert current[versions.OWN].state == versions.CURRENT
    editable = versions.check(_machine(tmp_path, run=pip, own=lambda: versions.Own(
        "0.2.540", versions.EDITABLE, "python", "C:/checkout")), _seen())  # fmt: skip
    assert editable[versions.OWN].state == versions.UNCHECKED
    assert "git updates it" in editable[versions.OWN].said
    uv = Answers({("uv", "tool", "list"): (0, "manuscript-guard v0.2.540\n"),
                  ("uv", "tool", "list", "--outdated"):
                      (0, "manuscript-guard v0.2.540 [latest: 0.2.547]\n")})
    tool = versions.check(_machine(tmp_path, programs=("uv",), run=uv, own=lambda: versions.Own(
        "0.2.540", versions.UV_TOOL, "python")), _seen())  # fmt: skip
    assert versions.update_commands(tool.values()) == (
        ("uv", "tool", "upgrade", "manuscript-guard"),)
    dev = versions.check(_machine(tmp_path, run=pip, own=lambda: versions.Own(
        "0.2.548.dev3", versions.PIP, "python")), _seen())[versions.OWN]  # fmt: skip
    assert dev.state == versions.UNCHECKED and "cannot be compared" in dev.said
    tree = versions.check(_machine(tmp_path, run=pip, own=lambda: versions.Own(
        "0.2.547", versions.SOURCE, "python", "/src/manuscript_guard")), _seen())  # fmt: skip
    assert tree[versions.OWN].state == versions.UNCHECKED
    assert "source tree at /src/manuscript_guard: git updates it" in tree[versions.OWN].said


#: The folders the running copy of manuscript-guard lies in: its source folder, and the one above.
SRC = Path(versions.__file__).resolve().parents[2]
CHECKOUT = SRC.parent


class _Dist:
    """A distribution's metadata, as `importlib.metadata` hands it over, installed in `site`."""

    def __init__(self, version: str, files: dict[str, str], site: Path = SRC):
        self.version, self.files, self.site = version, files, site

    def read_text(self, name: str) -> str | None:
        return self.files.get(name)

    def locate_file(self, name: str) -> Path:
        return self.site / name


def _editable(version: str, checkout: Path) -> _Dist:
    return _Dist(version, {"direct_url.json": json.dumps(
        {"url": checkout.as_uri(), "dir_info": {"editable": True}})}, Path("/site-packages"))


def test_own_reads_the_version_installed_now_not_the_one_imported(monkeypatch) -> None:
    """Round 1 of the review of #1068: `__version__` keeps the version the package was
    imported with, so after an update it held the plugin to the old one."""
    from importlib import metadata

    monkeypatch.setattr(metadata, "distribution", lambda _name: _Dist("9.9.9", {}))
    assert (versions.own().version, versions.own().kind) == ("9.9.9", versions.PIP)

    def absent(_name):
        raise metadata.PackageNotFoundError("manuscript-guard")

    monkeypatch.setattr(metadata, "distribution", absent)
    assert versions.own().kind == versions.SOURCE, "a source tree is git's, not pip's"


def test_an_editable_install_is_held_to_the_version_git_checked_out(monkeypatch) -> None:
    """Round 2 of the review of #1068: `pip install -e` writes the version once, and
    `git pull` moves `__version__` alone."""
    from importlib import metadata

    import manuscript_guard

    monkeypatch.setattr(manuscript_guard, "__version__", "0.2.547")
    monkeypatch.setattr(metadata, "distribution", lambda _name: _editable("0.2.500", CHECKOUT))
    mine = versions.own()
    assert (mine.version, mine.kind) == ("0.2.547", versions.EDITABLE)
    assert Path(mine.checkout) == CHECKOUT


def test_a_copy_that_is_not_the_installed_one_is_a_source_tree(monkeypatch, tmp_path) -> None:
    """Round 2 of the review of #1068, point 2: a checkout run through PYTHONPATH beside an
    installed wheel, or beside an editable install of another checkout, is not offered pip."""
    from importlib import metadata

    for dist in (_Dist("0.2.540", {}, tmp_path / "site-packages"), _editable("0.2.540", tmp_path)):
        monkeypatch.setattr(metadata, "distribution", lambda _name, dist=dist: dist)
        mine = versions.own()
        assert mine.kind == versions.SOURCE and Path(mine.checkout) == SRC / "manuscript_guard"


def test_doctor_s_help_says_the_updates_are_commands_a_line_each(capsys) -> None:
    with pytest.raises(SystemExit):
        main(["doctor", "--help"])
    said = " ".join(capsys.readouterr().out.split())
    assert "the commands that update them, a line each" in said
    assert "the line that updates" not in said


def test_a_checkout_inside_the_editable_one_is_a_source_tree_of_its_own(monkeypatch) -> None:
    """Round 3 of the review of #1068, point 4: a worktree under the editable checkout's
    .claude/worktrees, run through PYTHONPATH, is not the checkout pip installed."""
    from importlib import metadata

    monkeypatch.setattr(metadata, "distribution",
                        lambda _name: _editable("0.2.540", CHECKOUT.parent))  # fmt: skip
    assert versions.own().kind == versions.SOURCE


def test_a_file_linked_into_a_cache_is_still_the_installed_copy(tmp_path) -> None:
    """Round 3 of the review of #1068, point 3: under uv's `--link-mode symlink` a file in
    site-packages links into uv's cache."""
    cache, site = tmp_path / "cache", tmp_path / "site-packages" / "manuscript_guard"
    cache.mkdir()
    site.parent.mkdir()
    (cache / "versions.py").write_text("", "utf-8")
    try:
        if os.name == "nt":  # a junction needs no administrator's rights, as a link would
            import _winapi

            _winapi.CreateJunction(str(cache), str(site))
        else:
            site.symlink_to(cache, target_is_directory=True)
    except OSError:
        pytest.skip("this system makes no link here")
    assert (site / "versions.py").resolve().parent == cache.resolve()
    assert versions._under((site / "versions.py").absolute(), str(tmp_path / "site-packages"))
    assert not versions._under(cache / "versions.py", str(tmp_path / "site-packages"))


def test_a_file_url_is_read_as_this_system_writes_a_path() -> None:
    if os.name == "nt":
        assert versions.path_of("file:///C:/x/checkout") == "C:\\x\\checkout"
    else:
        assert versions.path_of("file:///home/u/checkout") == "/home/u/checkout"
    assert versions.path_of("checkout") == "checkout"


CLAUDE = "/bin/claude"


def test_the_plugin_is_held_to_the_package_and_updated_from_its_own_marketplace(tmp_path):
    listed = [{"id": "manuscript-guard@my-market", "version": "0.2.530"},
              {"id": "other@my-market", "version": "9.9.9"}]
    run = Answers({(CLAUDE, "plugin", "list"): (0, json.dumps(listed))})
    mine = versions.Own("0.2.547", versions.PIP, "python")
    machine = _machine(tmp_path, programs=("claude",), run=run, own=lambda: mine)
    plugin = versions.check(machine, _seen())[versions.PLUGIN]
    assert plugin.state == versions.OUTDATED
    assert plugin.commands == ((CLAUDE, "plugin", "marketplace", "update", "my-market"),
                               (CLAUDE, "plugin", "update", "manuscript-guard@my-market"))
    level = Answers({(CLAUDE, "plugin", "list"): (0, json.dumps(
        [{"id": "manuscript-guard@m", "version": "0.2.547"}]))})
    machine = _machine(tmp_path, programs=("claude",), run=level, own=lambda: mine)
    assert versions.check(machine, _seen())[versions.PLUGIN].state == versions.CURRENT
    assert versions.PLUGIN not in versions.check(_machine(tmp_path, own=lambda: mine), _seen())
    odd = Answers({(CLAUDE, "plugin", "list"): (0, json.dumps(
        [{"id": "manuscript-guard@m; rm -rf ~", "version": "0.2.530"}]))})
    machine = _machine(tmp_path, programs=("claude",), run=odd, own=lambda: mine)
    unsafe = versions.check(machine, _seen())[versions.PLUGIN]
    assert unsafe.state == versions.OUTDATED and unsafe.commands == ()
    assert "/plugin menu" in unsafe.said


def test_the_plugin_is_held_to_an_editable_install_s_version_as_git_checked_it_out(
        tmp_path, monkeypatch) -> None:  # fmt: skip
    """Round 2 of the review of #1068, reproduced: an editable install's files said 0.2.500,
    and the plugin at 0.2.530 read as newer than the package, while the session-start hook,
    which reads `__version__`, warned."""
    from importlib import metadata

    import manuscript_guard

    monkeypatch.setattr(manuscript_guard, "__version__", "0.2.547")
    monkeypatch.setattr(metadata, "distribution", lambda _name: _editable("0.2.500", CHECKOUT))
    run = Answers({(CLAUDE, "plugin", "list"): (0, json.dumps(
        [{"id": "manuscript-guard@m", "version": "0.2.530"}]))})
    machine = _machine(tmp_path, programs=("claude",), run=run, own=versions.own)
    found = versions.check(machine, _seen())
    assert found[versions.PLUGIN].state == versions.OUTDATED
    assert "behind this package (0.2.547)" in found[versions.PLUGIN].said
    assert found[versions.OWN].said.startswith("0.2.547, an editable install")


@pytest.mark.parametrize("run", [
    Answers({(CLAUDE, "plugin", "list"): (1, "")}),
    Answers(raises={(CLAUDE,): subprocess.TimeoutExpired(CLAUDE, 120)}),
    Answers(raises={(CLAUDE,): OSError("not a program")}),
])  # fmt: skip
def test_a_claude_that_fails_leaves_the_plugin_not_checked(tmp_path, run) -> None:
    mine = versions.Own("0.2.547", versions.PIP, "python")
    machine = _machine(tmp_path, programs=("claude",), run=run, own=lambda: mine)
    plugin = versions.check(machine, _seen())[versions.PLUGIN]
    assert plugin.state == versions.UNCHECKED and "did not say" in plugin.said
    # The questions are asked side by side, so claude's need not come first: pip's did, on
    # CI's Python 3.14.
    claude = [call for call in run.calls if os.path.basename(call[0]) == "claude"]
    assert claude and all(call[0] == CLAUDE for call in claude), "claude is run as found"


def test_after_an_update_the_plugin_is_held_to_the_package_now_installed(tmp_path) -> None:
    """Round 1 of the review of #1068, reproduced: `uv tool upgrade` exits 2 with os error 32
    though the package is updated, and `claude plugin update` fails. The plugin, still at the
    old version, is behind the package uv now has, however old the version in memory."""
    stale = versions.Own("0.2.540", versions.UV_TOOL, "python")
    run = Answers({("uv", "tool", "list"): (0, "manuscript-guard v0.2.547\n- manuscript-guard\n"),
                   ("uv", "tool", "list", "--outdated"): (0, ""),
                   (CLAUDE, "plugin", "list"): (0, json.dumps(
                       [{"id": "manuscript-guard@m", "version": "0.2.540"}]))})
    machine = _machine(tmp_path, programs=("uv", "claude"), run=run, own=lambda: stale)
    again = versions.check(machine, _seen())
    assert again[versions.OWN].state == versions.CURRENT
    assert again[versions.PLUGIN].state == versions.OUTDATED
    planned = planning.Plan(probe.WINDOWS, "winget", updates=(
        ("uv", "tool", "upgrade", "manuscript-guard"), (CLAUDE, "plugin", "update", "m")),
        updated=(versions.OWN, versions.PLUGIN))  # fmt: skip
    failing = Answers({("uv", "tool", "upgrade"): (2, ""), (CLAUDE, "plugin", "update"): (1, "")})
    code, out = _install(tmp_path, planned, failing,
                         recheck=lambda: versions.check(machine, _seen()))  # fmt: skip
    assert code == 1
    assert "Asked again, these are now up to date: manuscript-guard." in out
    assert "Still out of date: its plugin." in out


def test_r_s_packages_are_asked_of_cran_but_left_to_renv_in_an_renv_project(tmp_path) -> None:
    run = Answers({("/bin/r-packages",): (0, "MG_OLD jsonlite 1.8.0 1.9.1 \nMG_DONE\n")})
    machine = _machine(tmp_path, run=run)
    found = versions.check(machine, _seen("r-packages"))
    assert found["r-packages"].state == versions.OUTDATED
    assert found["r-packages"].r_names == ("jsonlite",)
    project = planning.Project(root=tmp_path, languages=("r",))
    planned = planning.plan(_seen("r-packages", "r"), project, probe.WINDOWS, {}.get, found)
    assert "install.packages(c('jsonlite')" in planned.r_code
    renv = versions.check(machine, _seen("r-packages"), renv=True)["r-packages"]
    assert renv.state == versions.UNCHECKED and "renv::status()" in renv.said
    offline = Answers({("/bin/r-packages",): (0, "Warning: unable to access index\n")})
    unasked = versions.check(_machine(tmp_path, run=offline), _seen("r-packages"))
    assert unasked["r-packages"].state == versions.UNCHECKED


def _profile_with(tmp_path: Path, version: str) -> None:
    extensions = (tmp_path / "home" / ".zotero" / "zotero" / "abc.default" / "extensions")
    extensions.mkdir(parents=True)
    with zipfile.ZipFile(extensions / f"{probe.BETTER_BIBTEX_ID}.xpi", "w") as xpi:
        xpi.writestr("manifest.json", json.dumps({"version": version}))


def test_better_bibtex_is_held_to_its_latest_release_on_github(tmp_path) -> None:
    _profile_with(tmp_path, "7.0.1")
    asked = []

    def release(url):
        asked.append(url)
        return Response(200, {}, json.dumps({"tag_name": "v7.0.5"}).encode())

    machine = _machine(tmp_path, system=probe.LINUX, release=release)
    bbt = versions.check(machine, _seen("better-bibtex"))["better-bibtex"]
    assert (bbt.state, bbt.installed, bbt.latest, bbt.xpi) == (versions.OUTDATED, "7.0.1",
                                                              "7.0.5", True)
    assert asked == [versions.RELEASE_API]
    planned = planning.plan(_seen("better-bibtex"), Project(), probe.LINUX, {}.get,
                            {"better-bibtex": bbt})  # fmt: skip
    assert planned.better_bibtex and not planned.empty
    unasked = versions.check(_machine(tmp_path, system=probe.LINUX), _seen("better-bibtex"))
    assert unasked["better-bibtex"].state == versions.UNCHECKED

    def beta(_url):
        return Response(200, {}, json.dumps({"tag_name": "v7.0.5-beta.2"}).encode())

    odd = versions.check(_machine(tmp_path, system=probe.LINUX, release=beta),
                         _seen("better-bibtex"))["better-bibtex"]  # fmt: skip
    assert odd.state == versions.UNCHECKED and "cannot be compared" in odd.said


def test_a_machine_asks_github_and_its_own_install_only_where_it_is_handed_how(tmp_path):
    """A test's machine opens no connection; `here()` is the one that does."""
    machine = _machine(tmp_path)
    assert machine.release is None and machine.own is None
    assert probe.here().release is probe._release
    assert probe.here().own is versions.own


# ---------------------------------------------------------------------------- what is said


def test_the_report_says_what_is_older_what_was_not_checked_and_the_update_line(tmp_path):
    run = Answers({("winget", "upgrade"): (0, WINGET_TABLE)})
    mine = versions.Own("0.2.547", versions.EDITABLE, "python", "C:/checkout")
    machine = _machine(tmp_path, programs=("winget",), run=run, own=lambda: mine)
    seen = _seen("pandoc", "zotero-mcp")
    found = versions.check(machine, seen)
    planned = planning.plan(seen, Project(), probe.WINDOWS, machine.which, found)
    out = say.text(seen, Project(), planned, found)
    assert "out of date: 3.9.0.2 installed; winget has 3.14" in out
    assert "To update what is out of date, run this:" in out
    assert f"  {' '.join(versions.WINGET_UPGRADE)} JohnMacFarlane.Pandoc" in out
    assert "manuscript-guard itself\n  unknown  manuscript-guard: 0.2.547, an editable" in out
    assert "Not checked for a newer version: the Zotero MCP server (not installed with uv" in out
    assert "Or run `manuscript-guard doctor --install`" in out


def test_json_with_versions_follows_its_schema(tmp_path, monkeypatch, capsys) -> None:
    run = Answers({("winget", "upgrade"): (0, WINGET_TABLE)})
    fake = probe.Machine(system=probe.WINDOWS, which={"pandoc": "/bin/pandoc",
                                                      "winget": "w"}.get,
                         run=run, home=tmp_path / "home", exists=lambda path: False,
                         zotero_ping=lambda: False)  # fmt: skip
    monkeypatch.setattr(doctor, "here", lambda: fake)
    assert main(["doctor", str(tmp_path), "--json"]) == 1
    said = json.loads(capsys.readouterr().out)
    Draft202012Validator(load_schema("doctor")).validate(said)
    pandoc = next(item for item in said["versions"] if item["key"] == "pandoc")
    assert (pandoc["state"], pandoc["latest"]) == ("outdated", "3.14")
    assert said["plan"]["updated"] == ["pandoc"]
    assert said["plan"]["updates"] == [[*versions.WINGET_UPGRADE, "JohnMacFarlane.Pandoc"]]


# ---------------------------------------------------------------------------- --install


def _plan_with_update() -> planning.Plan:
    return planning.Plan(probe.WINDOWS, "winget",
                         updates=((*versions.WINGET_UPGRADE, "JohnMacFarlane.Pandoc"),
                                  ("uv", "tool", "upgrade", "zotero-mcp-server")),
                         updated=("pandoc", "zotero-mcp"))  # fmt: skip


def _install(tmp_path, plan, run, recheck=None, answer="yes"):
    lines = []
    code = installing.install(plan, home=tmp_path, ask=lambda _q: answer,
                              terminal=lambda: True, run=run, find_rscript=lambda: None,
                              out=lines.append, err=lines.append, recheck=recheck)
    return code, "\n".join(lines)


def test_a_plugin_command_that_outlasts_its_limit_is_followed_by_the_next_then_a_look(
        tmp_path) -> None:  # fmt: skip
    """What the Known-gaps entry on an npm claude.cmd says of `--install` (round 5 of the
    review of #1068): the marketplace update stopped, the plugin update still runs, and only
    then does doctor look again."""
    claude = "C:/npm/claude.cmd"
    plan = planning.Plan(probe.WINDOWS, "winget", updates=(
        (claude, "plugin", "marketplace", "update", "manuscript-guard"),
        (claude, "plugin", "update", "manuscript-guard@manuscript-guard")),
        updated=(versions.PLUGIN,))  # fmt: skip
    run = Answers(raises={(claude, "plugin", "marketplace"): subprocess.TimeoutExpired(claude, 1)})
    looked: list[int] = []

    def recheck() -> dict:
        looked.append(len(run.calls))
        return {versions.PLUGIN: versions.Version(versions.PLUGIN, versions.CURRENT, "now")}

    _code, out = _install(tmp_path, plan, run, recheck=recheck)
    assert [call[2] for call in run.calls] == ["marketplace", "update"]
    assert looked == [2], "the look comes after both commands"
    assert "stopped: C:/npm/claude.cmd did not finish" in out


def test_updates_are_shown_before_the_yes_and_run_only_after_it(tmp_path) -> None:
    run = Answers()
    code, out = _install(tmp_path, _plan_with_update(), run, answer="no")
    assert code == 1 and run.calls == []
    assert "update: uv tool upgrade zotero-mcp-server" in out
    code, out = _install(tmp_path, _plan_with_update(), run)
    assert code == 0 and run.calls[-1] == ["uv", "tool", "upgrade", "zotero-mcp-server"]
    assert "keeps the old version until it is restarted" in out


def test_an_update_that_says_it_failed_is_asked_about_again(tmp_path) -> None:
    """uv on Windows: the launcher a running session holds cannot be copied, though the
    package was updated (os error 32)."""
    run = Answers({("uv", "tool", "upgrade"): (2, "")})
    pandoc = versions.Version("pandoc", versions.CURRENT, "winget has no newer version")
    now_current = {"pandoc": pandoc,
                   "zotero-mcp": versions.Version("zotero-mcp", versions.CURRENT, "0.18.0")}
    code, out = _install(tmp_path, _plan_with_update(), run, recheck=lambda: now_current)
    assert code == 0
    assert "Asked again, these are now up to date: pandoc, the Zotero MCP server." in out
    still = {"pandoc": pandoc,
             "zotero-mcp": versions.Version("zotero-mcp", versions.OUTDATED, "0.13.1")}
    code, out = _install(tmp_path, _plan_with_update(), run, recheck=lambda: still)
    assert code == 1 and "Still out of date: the Zotero MCP server." in out
    assert "uv exited 2: uv tool upgrade zotero-mcp-server" in out, "the command is named"
    slow = Answers(raises={("uv", "tool", "upgrade"): subprocess.TimeoutExpired("uv", 1)})
    _code, out = _install(tmp_path, _plan_with_update(), slow, recheck=lambda: still)
    assert "did not finish in 240 minutes: uv tool upgrade zotero-mcp-server" in out
    absent = Answers(raises={("uv", "tool", "upgrade"): OSError("no uv")})
    _code, out = _install(tmp_path, _plan_with_update(), absent, recheck=lambda: still)
    assert "could not be run: no uv: uv tool upgrade zotero-mcp-server" in out
    silent = {"pandoc": pandoc,
              "zotero-mcp": versions.Version("zotero-mcp", versions.UNCHECKED, "no answer")}
    code, out = _install(tmp_path, _plan_with_update(), run, recheck=lambda: silent)
    assert code == 1 and "no answer came for: the Zotero MCP server" in out
    code, _out = _install(tmp_path, _plan_with_update(), run)
    assert code == 1
