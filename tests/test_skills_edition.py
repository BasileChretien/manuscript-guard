"""The skills-only edition of the plugin, which Anthropic's plugin directory lists: what
tools/skills_edition.py writes from plugin/, the skills' wording that has to hold without the
hooks, and the workflow that pushes the edition to its own repository at each release
(.github/workflows/skills-edition.yml), which runs only on GitHub and is held here by its
shape."""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parent.parent
TOOL = REPO / "tools" / "skills_edition.py"
PLUGIN = REPO / "plugin"
SKILLS = PLUGIN / "skills"
MANIFEST = PLUGIN / ".claude-plugin" / "plugin.json"
WORKFLOWS = REPO / ".github" / "workflows"
PUSHES = WORKFLOWS / "skills-edition.yml"
PUBLISH = WORKFLOWS / "publish.yml"
#: The edition's name and its repository, as the tool writes them and the workflow pushes.
NAME = "manuscript-guard-skills"
TARGET = "BasileChretien/manuscript-guard-skills"
#: GitHub's SSH host key, as https://api.github.com/meta listed it on 2026-12-17.
GITHUB_HOST_KEY = (
    "github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl"
)
#: The title of the edition's entry in Known gaps.
GAP = "The skills-only edition has no hooks, and is written from the newest `v` tag"
#: The text Anthropic's directory takes in a new plugin of an organization it has not verified,
#: 500 KiB in all but images by its refusal of 0.2.582 (read 2027-01-02), less 2 KiB since it
#: does not say how it counts.
MOST_TEXT = (500 - 2) * 1024
#: A command that fetches code. The directory asks for it to be left out of a skill and given in
#: the README (claude.com/docs/plugins/pre-submission-checklist, read 2027-01-02).
FETCHES = re.compile(
    r"\b(?:pip3? install|pipx (?:install|run)|uvx|uv (?:run|add|tool|pip)|npx|bunx"
    r"|(?:npm|pnpm|yarn|bun|brew|winget|apt(?:-get)?|conda|pixi) (?:install|add|dlx|global)"
    r"|git clone|R CMD INSTALL)\b|\binstall_(?:github|git|url)\(|\binstall\.packages\("
)
#: What the edition holds besides the skills.
OWN = {
    ".claude-plugin/plugin.json",
    ".claude-plugin/marketplace.json",
    ".claude-plugin/icon.png",
    "LICENSE",
    "README.md",
    "PRIVACY.md",
}


def _load_tool():
    spec = importlib.util.spec_from_file_location("skills_edition_tool", TOOL)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def tool():
    return _load_tool()


@pytest.fixture(scope="module")
def edition(tool) -> dict[str, bytes]:
    return tool.edition()


def _run(*args: str) -> subprocess.CompletedProcess:
    """tools/skills_edition.py run as the workflow runs it, isolated, and without the site
    packages, so that neither the package nor PyYAML can be imported."""
    return subprocess.run([sys.executable, "-I", "-S", str(TOOL), *args],
                          capture_output=True, text=True, timeout=60, check=False)  # fmt: skip


def _full() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


# ------------------------------------------------------------------------ the edition


def test_the_edition_holds_the_plugin_s_skills_byte_for_byte_and_no_hook(edition) -> None:
    skills = {
        path.relative_to(PLUGIN).as_posix(): path.read_bytes()
        for path in sorted(SKILLS.rglob("*"))
        if path.is_file()
    }
    assert {name: data for name, data in edition.items() if name.startswith("skills/")} == skills
    assert set(edition) - set(skills) == OWN
    assert not [name for name in edition if name.startswith("hooks/")]


def test_its_manifest_is_the_plugin_s_under_a_name_of_its_own(edition, tool) -> None:
    """Two plugins of one name from two marketplaces both load, and Claude Code leaves out the
    hooks of one of them: under the full plugin's name, the edition beside it could take its
    hooks away."""
    own, full = json.loads(edition[".claude-plugin/plugin.json"]), _full()
    assert own["name"] == NAME != full["name"]
    assert set(own) == {"name", "description", *tool.KEPT, "repository", "privacyPolicyUrl"}
    assert own["repository"] == f"https://github.com/{TARGET}"
    for key in tool.KEPT:
        assert own[key] == full[key], key
    assert "without its hooks" in own["description"]
    assert "github.com/BasileChretien/manuscript-guard " in own["description"]


def test_a_component_the_full_manifest_declares_is_left_out(tool) -> None:
    """The full plugin's hooks are its `hooks/hooks.json`, which the edition never copies. A
    manifest may declare components too, and the edition takes from it only what it names."""
    full = {**_full(), "hooks": "./more-hooks.json", "mcpServers": {"x": {"command": "x"}}}
    own = tool.manifest(full)
    assert "hooks" not in own and "mcpServers" not in own


def test_the_edition_is_its_own_marketplace(edition) -> None:
    """So that it installs from its repository as well as from the directory, with the line
    its README gives."""
    own = json.loads(edition[".claude-plugin/plugin.json"])
    market = json.loads(edition[".claude-plugin/marketplace.json"])
    ours = json.loads((REPO / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    assert market["name"] == NAME and market["owner"] == ours["owner"]
    (entry,) = market["plugins"]
    assert entry["name"] == NAME and entry["source"] == "./"
    for key in ("description", "version", "author", "license"):
        assert entry[key] == own[key], key
    readme = edition["README.md"].decode("utf-8")
    assert f"claude plugin marketplace add {TARGET}\n" in readme
    assert f"claude plugin install {NAME}@{market['name']}\n" in readme


def test_the_icon_and_the_licence_are_the_plugin_s_and_the_repository_s(edition) -> None:
    icon = PLUGIN / ".claude-plugin" / "icon.png"
    assert edition[".claude-plugin/icon.png"] == icon.read_bytes()
    assert edition["LICENSE"] == (REPO / "LICENSE").read_bytes()


def test_the_readme_is_one_the_directory_takes_and_says_what_is_missing(edition, tool) -> None:
    """The directory reads the README from the plugin's folder and refuses one under 40 words.
    Read on its own, each link leaves the repository. It says there are no hooks, how to
    take the full plugin instead, and what sends data, in the plugin's own words."""
    text = edition["README.md"].decode("utf-8")
    assert len(text.split()) >= 40
    for address in re.findall(r"\]\(([^)]+)\)", text):
        assert address.startswith("https://"), address
    assert "## Without hooks" in text and "This edition has none of them" in text
    remove, add, install = (
        f"claude plugin uninstall {NAME}\n",
        "claude plugin marketplace add BasileChretien/manuscript-guard\n",
        "claude plugin install manuscript-guard@manuscript-guard\n",
    )
    assert text.index(remove) < text.index(add) < text.index(install)
    plugin_readme = (PLUGIN / "README.md").read_text(encoding="utf-8")
    assert install in plugin_readme
    for title in tool.SHARED:
        assert f"## {title}\n\n{tool.section(plugin_readme, title)}" in text, title


def test_the_edition_stays_under_the_text_the_directory_takes(edition) -> None:
    """The directory refused 0.2.582 and 0.2.583 for over 500 KiB of text, which a new plugin
    may hold only from a Verified organization. Once it lists the plugin, this may go."""
    size = sum(len(data) for name, data in edition.items() if not name.endswith(".png"))
    assert size <= MOST_TEXT, (
        f"the edition holds {size / 1024:.1f} KiB of text, over {MOST_TEXT // 1024}: cut from "
        "plugin/skills what an agent would get right without it, such as what a command prints "
        "itself or what another page of the same skill says"
    )


def test_no_skill_gives_a_command_that_fetches_code(edition) -> None:
    """The R package's install line stood in results-binding until 2027-01-02, and fetched
    whatever commit was newest. The README says what to install, and where the R package comes
    from."""
    told = [
        f"{name}: {found.group(0)}"
        for name, data in edition.items()
        if name.startswith("skills/")
        for found in FETCHES.finditer(data.decode("utf-8"))
    ]
    assert told == []
    readme = edition["README.md"].decode("utf-8")
    assert "pip install manuscript-guard" in " ".join(readme.split())
    assert "`manuscriptguard`" in readme and "docs/install.md" in readme


@pytest.mark.parametrize(
    "said",
    [
        'R, after `remotes::install_github("x/y", subdir = "r/y")`:',
        "run `pip install manuscript-guard`",
        "`uvx manuscript-guard check`",
        "`pipx run manuscript-guard`",
        "`npx -y prettier`",
        "`brew install pandoc`",
        "`git clone https://example.org/x`",
        "or `R CMD INSTALL` on the same directory",
        '`install.packages("jsonlite")`',
    ],
)
def test_a_command_that_fetches_code_is_found(said: str) -> None:
    assert FETCHES.search(said)


@pytest.mark.parametrize(
    "said",
    [
        "run `pip show -f manuscript-guard` through `pipx runpip manuscript-guard`",
        "ask before installing anything",
        "Never run that command, `doctor --install` or a download yourself",
    ],
)
def test_a_command_that_fetches_nothing_is_left_alone(said: str) -> None:
    assert FETCHES.search(said) is None


def test_the_privacy_policy_the_manifest_names_is_a_file_the_edition_writes(edition, tool) -> None:
    """The directory asks its submitter to confirm that the plugin's privacy policy describes
    the data it handles. The edition's manifest names its PRIVACY.md on the branch the release
    pushes, and the README points to it. It says what the project's files hold of people, and
    what sends data in the plugin's own words, so that a command added to that section is in
    the policy at the next release."""
    own = json.loads(edition[".claude-plugin/plugin.json"])
    assert own["privacyPolicyUrl"] == f"https://github.com/{TARGET}/blob/main/PRIVACY.md"
    readme = edition["README.md"].decode("utf-8")
    assert f"[PRIVACY.md]({own['privacyPolicyUrl']})" in readme
    policy = edition["PRIVACY.md"].decode("utf-8")
    for address in re.findall(r"\]\(([^)]+)\)", policy):
        assert address.startswith("https://"), address
    assert "no telemetry" in policy
    assert "`authors.yaml`: each author's name, degrees, email address, ORCID identifier" in policy
    assert "who need not be authors" in policy and "The study's data" in policy
    # The one way anything reaches the author, which the skills offer, and the records it
    # is written from, kept outside the project.
    offered = [skill for skill in SKILLS.glob("*/SKILL.md")
               if "report-issue" in skill.read_text(encoding="utf-8")]  # fmt: skip
    assert offered and "`manuscript-guard report-issue`" in policy
    assert "`MANUSCRIPT_GUARD_NO_REPORTS=1` records nothing" in policy
    plugin_readme = (PLUGIN / "README.md").read_text(encoding="utf-8")
    sends = tool.section(plugin_readme, "What sends data")
    assert f"## What sends data\n\n{sends}" in policy


def test_a_section_the_plugin_s_readme_lacks_stops_the_edition(tool) -> None:
    with pytest.raises(SystemExit, match="no section `## The skills`"):
        tool.section("# manuscript-guard\n\n## The hooks\n\nFive.\n", "The skills")


def test_a_release_is_written_at_the_version_the_plugin_states(tmp_path: Path) -> None:
    version = _full()["version"]
    out = tmp_path / "out"
    ran = _run("--release", version, str(out))
    assert ran.returncode == 0, ran.stderr
    written = json.loads((out / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert written["version"] == version
    other = tmp_path / "other"
    ran = _run("--release", "0.0.1", str(other))
    assert ran.returncode != 0 and f"states {version}" in ran.stderr
    assert not other.exists() or not any(other.iterdir())


@pytest.mark.parametrize("version", ["", "1.0", "v0.2.1", "0.2.1 ", "0.2.1\n", "0.2.1;rm -rf",
                                     "0.2.1-rc1", "X.Y.Z", "../0.2.1",
                                     "١.٢.٣"])  # fmt: skip
def test_a_release_refuses_what_is_not_a_version(version: str, tmp_path: Path) -> None:
    out = tmp_path / "out"
    ran = _run("--release", version, str(out))
    assert ran.returncode != 0
    assert not out.exists() or not any(out.iterdir())


def test_it_writes_only_into_an_empty_folder(tmp_path: Path) -> None:
    (tmp_path / "kept.txt").write_text("", encoding="utf-8")
    ran = _run(str(tmp_path))
    assert ran.returncode != 0 and "not an empty folder" in ran.stderr
    assert [path.name for path in tmp_path.iterdir()] == ["kept.txt"]


# Skipped where Claude Code is absent. CI's plugin-manifests job writes the edition and
# validates it with the oldest version verified and the latest, with the directory's checks.
@pytest.mark.skipif(shutil.which("claude") is None, reason="Claude Code is not installed")
@pytest.mark.parametrize("manifest", ["plugin.json", "marketplace.json"])
def test_claude_code_accepts_the_edition(manifest: str, tmp_path: Path) -> None:
    out = tmp_path / "edition"
    assert _run(str(out)).returncode == 0
    result = subprocess.run(
        [shutil.which("claude"), "plugin", "validate", str(out / ".claude-plugin" / manifest)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr


# ------------------------------------------------------------- the skills, without hooks
#
# The edition's skills are the plugin's, byte for byte, and `install-skills` copies the same
# for agent tools that run no hooks. So a skill that says what a hook does says it of where
# the hooks run: without them, "the hook asks the person" is untrue, and the agent reads that
# someone else will stop what it is told only to leave alone.

FENCED = re.compile(r"^```.*?^```", re.DOTALL | re.MULTILINE)
#: What a hook or a guard does: asks, puts something to the person, refuses, holds, says,
#: notes. "Run" is not among them: "the hooks run `manuscript-guard-hook`" says what they are.
DOES = (
    r"(?:(?:ask|put|refuse|hold|intercept|block|stop|say|note|tell|warn|remind|report|print"
    r"|show|record|write|flag|check|reject|prompt|send|add|mark|keep|give|act)s?"
    r"|catch(?:es)?|den(?:y|ies)|classif(?:y|ies))"
)
#: Those that are nouns too: after a hook named in the singular, "the hook check" is a noun,
#: and "the hook checks" or "the hook will check" a claim.
NOUNS = {"check", "report", "record", "prompt", "mark", "note"}
#: What may stand between the hook and what it does: "the hook will ask", "would refuse". A
#: "not" or a "never" is not among them, so "the hook does not ask" is no claim.
MODAL = r"(?:will|would|can|could|may|might|should|must|does|do|did)"
ADVERBS = r"(?:\s+(?:then|also|only|always|still|first|now|again|instead))*"
#: A hook or a guard by its name: not "no hook", nor the `manuscript-guard-hook` command.
NAMED = r"(?<!\bno )(?<!manuscript-guard-)\b(?:hooks?|(?:write|submission) guard)"


def _acting(who: str) -> str:
    return rf"(?P<who>{who}){ADVERBS}(?:\s+(?P<modal>{MODAL}))?{ADVERBS}\s+(?P<verb>{DOES})\b"


#: A hook or a guard that acts, as it does or as it would.
ACTS = re.compile(_acting(NAMED) + r"|\bby the (?:hooks?|(?:write|submission) guard)\b", re.I)
#: A clause that opens on "it" or "they" acting, and what the clause before must name for
#: the pronoun to stand for a hook: one hook or guard for "it", the hooks or two for "they".
PRONOUN = re.compile(r"^(?:(?:and|but|so)\s+)?" + _acting(r"\b(?:it|they)"), re.IGNORECASE)
ANTECEDENT = {
    "it": re.compile(r"(?<!manuscript-guard-)\b(?:hook|(?:write|submission) guard)\b", re.I),
    "they": re.compile(
        rf"(?<!manuscript-guard-)\bhooks\b|{NAMED}\s+and\s+(?:(?:the|a)\s+)?(?:[\w-]+\s+)?"
        rf"{NAMED}\b",
        re.IGNORECASE,
    ),
}
#: What says that it holds only where the hooks run. "Where they run" is not among them: the
#: words do not say what runs.
QUALIFIER = (
    r"where (?:the hooks run|the agent tool (?:runs the toolkit's hooks"
    r"|tells the hooks which release))\b"
)
WHERE = re.compile(rf"\b{QUALIFIER}", re.IGNORECASE)
#: A qualifier that opens a sentence, which holds for all of it up to a semicolon.
LEADS = re.compile(rf"^[\W_]*(?:(?:and|but|so)\s+)?{QUALIFIER}", re.IGNORECASE)
#: Where a sentence's clauses part: a comma before a conjunction, a colon, and a conjunction
#: before a qualifier.
CLAUSES = re.compile(
    r",\s+(?=(?:and|but|so|while|whereas)\s)|:\s+|\s+(?=(?:and|but|so)\s+where\b)",
    re.IGNORECASE,
)
SPAN = re.compile(r"`[^`]*`")


def _acts(found: re.Match | None) -> bool:
    """Whether what was found says a hook acts: all but one of NOUNS as it is, after a hook,
    a guard or "it" with no modal between."""
    if found is None or found.group("who") is None:
        return found is not None
    who = found.group("who").lower()
    return (
        found.group("modal") is not None
        or found.group("verb").lower() not in NOUNS
        or who.endswith("hooks")
        or who == "they"
    )


def hook_claims(text: str) -> list[str]:
    """The sentences of a skill's page with a clause that says a hook acts, by its name or by
    "it" or "they" for one the clause before named, and not that it holds only where the
    hooks run. A qualifier holds for its own clause and, opening a sentence, for the rest of
    it up to a semicolon. Headings, code blocks and code spans are left out."""
    if text.startswith("---\n"):
        text = text.split("---\n", 2)[2]
    lines = [line for line in FENCED.sub("", text).splitlines() if not line.startswith("#")]
    flat = " ".join(" ".join(lines).split())
    found, before = [], ""
    for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z`*(])|\s+-\s+(?=\S)", flat):
        for part in SPAN.sub("code", sentence).split(";"):
            led = bool(LEADS.search(part.strip()))
            for clause in (clause.strip() for clause in CLAUSES.split(part)):
                said = PRONOUN.match(clause)
                stands = _acts(said) and bool(ANTECEDENT[said["who"].lower()].search(before))
                acts = stands or any(_acts(each) for each in ACTS.finditer(clause))
                if acts and not (led or WHERE.search(clause)) and sentence not in found:
                    found.append(sentence)
                before = clause
    return found


def test_a_skill_says_what_a_hook_does_only_of_where_the_hooks_run() -> None:
    pages = sorted([*SKILLS.glob("*/SKILL.md"), *SKILLS.glob("*/references/*.md")])
    found = {
        page.relative_to(SKILLS).as_posix(): claims
        for page in pages
        if (claims := hook_claims(page.read_text(encoding="utf-8")))
    }
    assert found == {}


@pytest.mark.parametrize(
    "said",
    [
        # The eight sentences of the skills that said so before the edition, each cut short.
        "The hook asks before either.",
        "So the hooks put an agent's `checker import` to the person, as they do `approve`.",
        "And the hook puts to the author any edit of yours that names a judge.",
        "And the write hook puts to the person any edit that records a decision.",
        "The hook asks the person before an agent runs `audit` with `--journal`.",
        "The hooks refuse the first and put the others to the person.",
        "The hooks put the first two to the author, and refuse `--publish` to you.",
        "The\nhook asks them too.",
        "The write guard refuses edits to `profiles/reporting/*.yaml`.",
        "A command that copies a `.docx` can be intercepted by the submission guard.",
        # A hook said to act with a modal or another verb, and a "they" that names nothing.
        "The hook will ask the person first.",
        "The hook would refuse it.",
        "The session-start hook says the paper is clean.",
        "The after-edit hook notes the numbers and classifies them.",
        "Where they run, five hooks act in any directory that has a `paper.yaml` above it.",
        # A pronoun that stands for the hooks, after them; a qualifier with the wrong object;
        # a qualifier that reaches neither another clause of its own nor past a semicolon.
        "The hooks run on every edit. They refuse writes to `build/`.",
        "The hooks run on every edit, and they will refuse writes to `build/`.",
        "The write guard comes with the plugin. It then refuses writes to `build/`.",
        "Where the agent tool tells the hooks nothing, the write guard refuses edits.",
        "The write guard refuses edits to `build/`, and where the hooks run the hook asks first.",
        "Where the hooks run, the hook asks; the submission guard refuses the command.",
        "Where the hooks run, the hook asks; it then refuses the command.",
        "The write guard refuses edits where the hooks run. It then asks the person.",
        "The write guard refuses edits to `build/` and where the hooks run the hook asks first.",
        "The write guard refuses edits: where the hooks run, the hook asks.",
        # Two hooks or guards at once, one of the hooks, and a hook named with a hyphen.
        "The write guard and the submission guard refuse edits to `build/`.",
        "The session-start hook and the write guard ask the person first.",
        "The write guard and the submission guard come with the plugin. They refuse edits.",
        "One of the hooks refuses edits to `build/`.",
        "The after-edit-hook notes the numbers.",
        # A word that is a noun too, read as a verb after a modal, after "hooks" or "they".
        "The hook will check the stage.",
        "The hooks check the stage.",
        "The hooks run. They check the stage.",
    ],
)
def test_the_hook_check_finds_a_hook_said_to_act_everywhere(said: str) -> None:
    assert hook_claims(said) != []


@pytest.mark.parametrize(
    "said",
    [
        "Where the hooks run, they ask before either.",
        "The write guard refuses the edit where the hooks run, and `verify` re-runs it.",
        "Where the agent tool runs the toolkit's hooks, the line ends with Next.",
        "Do not edit anything under `results/`, even where no hook stops you.",
        "The hooks run `manuscript-guard-hook`, so the package must be on the `PATH`.",
        "## The hook asks\n\nNothing here.",
        "```\nthe hook asks\n```\n",
        "Where the hooks run, the five hooks act in any directory that has a `paper.yaml`.",
        "Where the hooks run, the hook asks, and the submission guard refuses the command.",
        "The hooks run on every edit. They refuse writes to `build/` where the hooks run.",
        "Where the hooks run, the hook asks, and it then refuses the command.",
        "The write guard comes with the plugin. It is not needed for `check`.",
        # A word that is a verb or a noun, read as a noun where the hook is not its subject.
        "Run the hook check by hand: `check` lists them all.",
        "The hook report and the hook prompt are printed by `check`.",
        "`manuscript-guard-hook` checks the stage, as manuscript-guard-hook checks it by hand.",
        "Its refusal reads `the write guard refuses results/`, naming the file.",
        "Where the agent tool tells the hooks which release the skills are from, the "
        "session-start hook says once when that release is newer.",
        "The hook does not ask, and never refuses.",
    ],
)
def test_the_hook_check_passes_what_holds_with_no_hooks(said: str) -> None:
    assert hook_claims(said) == []


# ------------------------------------------------------------------------ the workflow


def _workflow() -> dict:
    return yaml.safe_load(PUSHES.read_text(encoding="utf-8"))


def test_it_starts_after_a_release_and_asks_after_the_job_that_tags() -> None:
    """Started by name when a run of publish.yml has finished, it goes on where that run's job
    that tags the commit succeeded, found by its name: a name changed in one file and not the
    other would leave every release without its edition, and nothing would fail."""
    workflow, publish = _workflow(), yaml.safe_load(PUBLISH.read_text(encoding="utf-8"))
    # YAML 1.1 reads the key `on` as true.
    triggers = workflow[True]
    assert triggers["workflow_run"] == {"workflows": [publish["name"]], "types": ["completed"]}
    assert triggers["workflow_dispatch"]["inputs"]["tag"]["required"] is True
    named = re.search(r'select\(\.name == "([^"]+)"', PUSHES.read_text(encoding="utf-8"))
    assert named.group(1) in {job.get("name") for job in publish["jobs"].values()}


def test_it_runs_in_this_repository_only_and_only_once_turned_on() -> None:
    jobs = _workflow()["jobs"]
    first = " ".join(jobs["which"]["if"].split())
    pyproject = (REPO / "pyproject.toml").read_text(encoding="utf-8")
    here = re.search(r'^Source = "https://github\.com/([^"]+)"$', pyproject, re.MULTILINE)
    assert first.startswith(f"github.repository == '{here.group(1)}' "
                            "&& vars.MANUSCRIPT_GUARD_SKILLS_EDITION == 'true' && (")  # fmt: skip
    for condition in ("github.event.workflow_run.conclusion == 'success'",
                      "github.event.workflow_run.event == 'workflow_run'",
                      "github.event.workflow_run.head_repository.full_name == github.repository"):
        assert condition in first  # fmt: skip
    for name, job in jobs.items():
        assert name == "which" or job["needs"] == "which", name


def test_the_key_is_read_by_one_job_which_installs_nothing() -> None:
    """The deploy key can write to the edition's repository. The job that holds it runs only
    git, ssh and the standard library on the release's own files: nothing of PyPI's, and no
    action but the checkout."""
    workflow = _workflow()
    assert workflow["permissions"] == {}
    holding = [name for name, job in workflow["jobs"].items() if "secrets." in str(job)]
    assert holding == ["push"]
    push = workflow["jobs"]["push"]
    assert push["environment"]["name"] == "skills-edition"
    assert push["permissions"] == {"contents": "read"}
    steps = push["steps"]
    assert [step["uses"].split("@")[0] for step in steps if "uses" in step] == ["actions/checkout"]
    assert all(step["with"]["persist-credentials"] is False for step in steps if "uses" in step)
    assert [step["with"]["ref"] for step in steps if "uses" in step] == [
        "${{ needs.which.outputs.tag }}"
    ]
    scripts = [step["run"] for step in steps if "run" in step]
    for word in ("pip", "pip3", "uv", "uvx", "npm", "npx", "curl", "wget"):
        assert not [script for script in scripts if re.search(rf"\b{word}\b", script)], word
    assert scripts[0].startswith("python3 -I -S tools/skills_edition.py --release ")
    # Given to the step in its environment, never typed into a command.
    assert not [script for script in scripts if "${{" in script]
    assert [step["env"]["DEPLOY_KEY"] for step in steps if "DEPLOY_KEY" in step.get("env", {})] \
        == ["${{ secrets.SKILLS_EDITION_DEPLOY_KEY }}"]  # fmt: skip


def test_the_push_trusts_github_s_host_key_alone_and_goes_to_the_edition(tool) -> None:
    push = _workflow()["jobs"]["push"]
    script = push["steps"][-1]["run"]
    assert f'echo "{GITHUB_HOST_KEY}" > "$known"' in script
    assert "StrictHostKeyChecking=yes" in script and "GlobalKnownHostsFile=/dev/null" in script
    assert push["steps"][-1]["env"]["TARGET"] == TARGET == tool.TARGET
    assert push["environment"]["url"] == f"https://github.com/{TARGET}"
    # What the release no longer writes, a skill taken out, goes from the edition too.
    assert "git rm -r --quiet --ignore-unmatch ." in script
    assert script.index("git rm -r") < script.index("cp -a") < script.index("git push")


def test_only_a_release_s_push_waits_its_turn() -> None:
    """As template.yml's (round 1 of #1144): a group on the whole workflow would let a run of
    publish.yml that released nothing cancel a release's push that was waiting."""
    workflow = _workflow()
    assert "concurrency" not in workflow
    assert "concurrency" not in workflow["jobs"]["which"]
    assert workflow["jobs"]["push"]["concurrency"] == {"group": "skills-edition",
                                                       "cancel-in-progress": False}  # fmt: skip


def test_a_key_ssh_add_cannot_read_is_said_to_be_so() -> None:
    script = _workflow()["jobs"]["push"]["steps"][-1]["run"]
    (line,) = [line for line in script.splitlines() if "ssh-add -" in line]
    assert "2>" not in line and line.strip().startswith("if !"), line
    assert "::error::SKILLS_EDITION_DEPLOY_KEY is not a key ssh-add can read" in script


def test_the_edition_is_written_from_the_newest_tag_a_limit_known_gaps_names() -> None:
    """A limit, as for the template repository (Known gaps, "The skills-only edition"): where
    the release run tagged, the edition is written from the newest `v` tag. A change to how
    the tag is chosen updates that entry."""
    text = PUSHES.read_text(encoding="utf-8")
    assert "tag=$(git tag --list 'v*' --sort=-v:refname | head -n 1)" in text
    page = (REPO / "docs" / "design" / "known-gaps.md").read_text(encoding="utf-8")
    gaps = page.split("Closed since, and why", 1)[0]
    assert f"**{GAP}**" in gaps


def test_every_action_is_pinned_to_a_commit_with_its_release_named() -> None:
    lines = [line.strip() for line in PUSHES.read_text(encoding="utf-8").splitlines()
             if line.strip().startswith(("uses:", "- uses:"))]  # fmt: skip
    assert lines
    for line in lines:
        assert re.fullmatch(r"(- )?uses: [\w.-]+/[\w.-]+@[0-9a-f]{40} # v\d+(\.\d+)*", line), line


def test_only_the_oldest_claude_code_checks_the_edition_without_its_privacy_link(tool) -> None:
    """Claude Code 2.1.119 refuses `privacyPolicyUrl`, which only Anthropic's directory reads
    (Known gaps, "The skills-only edition"). CI's plugin-manifests job takes that key, and no
    other, out of the edition's manifest at 2.1.119 alone, after the edition is written and
    before its manifest is validated, so that the latest checks the manifest whole."""
    job = yaml.safe_load((WORKFLOWS / "ci.yml").read_text(encoding="utf-8"))["jobs"][
        "plugin-manifests"
    ]
    assert "2.1.119" in job["strategy"]["matrix"]["claude"]
    steps = job["steps"]
    runs = [step.get("run", "") for step in steps]
    written = next(i for i, run in enumerate(runs) if "tools/skills_edition.py" in run)
    (taken,) = [i for i, run in enumerate(runs) if "privacyPolicyUrl" in run]
    manifest = "edition/.claude-plugin/plugin.json"
    checked = next(i for i, run in enumerate(runs) if "validate" in run and manifest in run)
    assert written < taken < checked
    assert steps[taken]["if"] == "matrix.claude != 'latest'"
    assert re.findall(r'del d\["(\w+)"\]', runs[taken]) == ["privacyPolicyUrl"]
    assert "privacyPolicyUrl" in tool.OWN_LINKS
    page = (REPO / "docs" / "design" / "known-gaps.md").read_text(encoding="utf-8")
    assert "Claude Code 2.1.119" in page.split("Closed since, and why", 1)[0].split(f"**{GAP}**")[1]
