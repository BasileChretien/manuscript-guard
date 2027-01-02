"""Write the skills-only edition of the plugin: its skills, without its hooks.

    python tools/skills_edition.py OUT                    # the edition, at the plugin's version
    python tools/skills_edition.py --release 0.2.560 OUT  # the same, refused unless 0.2.560 is it

Anthropic's plugin directory lists a plugin with command hooks only from an organization it
has verified, so it lists manuscript-guard as manuscript-guard-skills: the skills of
`plugin/skills`, byte for byte, a manifest of its own, a marketplace that lists it alone, the
plugin's icon, the licence, a README that says what is missing and where the full plugin
is, and the privacy policy the directory asks for. Nothing of it is kept in this
repository. On each release, .github/workflows/skills-edition.yml runs this at the release's
tag with `--release` and pushes what it writes to
https://github.com/BasileChretien/manuscript-guard-skills, the repository the directory reads.
tests/test_skills_edition.py holds what it writes, and CI's plugin-manifests job validates
it. It imports only the standard library, so that the job holding the key to that repository
installs nothing.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PLUGIN = REPO / "plugin"
MANIFEST = PLUGIN / ".claude-plugin" / "plugin.json"
MARKETPLACE = REPO / ".claude-plugin" / "marketplace.json"
#: The edition's name, which is not the full plugin's: two plugins of one name from two
#: marketplaces both load, and Claude Code leaves out the hooks of one of them.
NAME = "manuscript-guard-skills"
#: The repository the release workflow pushes the edition to.
TARGET = "BasileChretien/manuscript-guard-skills"
HOME = "https://github.com/BasileChretien/manuscript-guard"
#: Where the directory, and anyone, reads the edition's privacy policy: its file on the
#: branch the release pushes.
PRIVACY_URL = f"https://github.com/{TARGET}/blob/main/PRIVACY.md"
#: What the edition's manifest says of itself besides what it takes from the full plugin's:
#: the directory's listing reads both.
OWN_LINKS = {"repository": f"https://github.com/{TARGET}", "privacyPolicyUrl": PRIVACY_URL}
#: What the edition's manifest takes from the full plugin's, as it is there. Any other key is
#: left out, so that a component the full plugin declares in its manifest (`hooks`,
#: `mcpServers`) never comes with it.
KEPT = ("version", "author", "homepage", "license", "keywords")
#: A version a release may be given: a tag's number, and nothing a shell or YAML would read.
#: ASCII digits, as the workflow's check of the tag has them: `\d` takes any script's.
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
#: The sections of the plugin's README that are as true of the edition, taken whole.
SHARED = ("The skills", "What sends data")

DESCRIPTION = (
    "Make every number in a scientific manuscript traceable to its source. The skills of "
    "manuscript-guard, without its hooks: setting up a paper project, drafting, literature "
    "verification, figure review, journal compliance, review panels, a co-author's check of "
    "what no gate can ask, the Word round trip and the response to reviewers. Needs the "
    "manuscript-guard Python package. For the hooks too, install the full plugin from "
    "github.com/BasileChretien/manuscript-guard in place of this one."
)

README = f"""\
# manuscript-guard-skills

The skills of [manuscript-guard]({HOME}) as a plugin without hooks, written for
Anthropic's plugin directory. manuscript-guard is a toolkit for writing a scientific
manuscript in which every number can be traced to its source. The skills work with its
Python package, which does the checking. Install the package first (`pip install
manuscript-guard`, or with `pipx` or `uv tool`): the skills tell the agent which of its
commands to run, and without it they do nothing. An analysis in R also uses the R package
`manuscriptguard`, which the R section of
[the installation page]({HOME}/blob/main/docs/install.md)
says how to install from manuscript-guard's repository.

Each release of manuscript-guard writes this repository from its own `plugin/skills`, so
nothing here is edited by hand. Report a problem, or propose a change, at
[manuscript-guard]({HOME}/issues).

## Installing

From Anthropic's plugin directory, or from this repository, which is its own marketplace:

```bash
claude plugin marketplace add {TARGET}
claude plugin install {NAME}@{NAME}
```

## The skills

{{skills}}
## Without hooks

The full plugin has five hooks besides these skills. They refuse an edit to a file the
toolkit writes itself, note the numbers just saved in a manuscript file, hold a command that
looks like a submission to the submission check, and say where the manuscript stands when a
session starts and after a turn that changed it. This edition has none of them, so nothing is
caught at the moment of the mistake. `check`, `build` and `submit` hold as they do
everywhere: an edited results file or an unbound number is reported when one of them next
runs. When a skill says what a hook does, that holds where the hooks run, and they do not
run here.

Nothing says when the skills and the package are from different releases, which the full
plugin's session-start hook says once. Update this plugin and upgrade the package together.

## The full plugin

manuscript-guard is its own plugin marketplace, from which the full plugin installs. Remove
this edition first: with both installed, every skill is there twice.

```bash
claude plugin uninstall {NAME}
claude plugin marketplace add BasileChretien/manuscript-guard
claude plugin install manuscript-guard@manuscript-guard
```

[Agent tools]({HOME}/blob/main/docs/agent-tools.md) says what the hooks do, and how Codex
and other agent tools install the skills.

## What sends data

{{sends}}
[PRIVACY.md]({PRIVACY_URL}) is the edition's privacy policy.

## Licence

MIT, as `LICENSE` says. Alpha: the skills and the package change with each release.
"""

PRIVACY = f"""\
# Privacy

The privacy policy of manuscript-guard-skills, the skills of
[manuscript-guard]({HOME})
as a plugin without hooks. Its author runs no service for it: the plugin has no account, no
server and no telemetry. Nothing reaches its author unless a person posts it, as a report on
manuscript-guard's public issue tracker (see "Reports of a fault" below).

## What the plugin is

Instructions for an agent, and nothing that runs: no hooks, no MCP server and no script. The
skills tell the agent which commands of the manuscript-guard Python package to run on the
author's own project, and the agent runs them on the author's machine.

## What it reads and stores

A project is a folder on the author's machine, and the commands read and write its files
there. Some of these files hold personal data:

- `authors.yaml`: each author's name, degrees, email address, ORCID identifier,
  affiliations, contributions, funding and competing interests; who declared the use of AI;
  and the people named in roles such as the statistician, the data custodian and the ethics
  lead, who need not be authors, with their email address, ORCID identifier and
  organisation where given.
- The records of what people decided: the name or ORCID identifier of an author who approves
  the manuscript or signs off a finding, of a person whose review is recorded, and of a
  co-author whose answers or Word comments are brought back.
- The study's data, which may be about people, read where the author keeps them. The agent
  can read them like any other file unless the operating system keeps it out, through
  another account, a container or a volume that is not mounted: nothing in this plugin does.
  `manuscript-guard vault check` says whether the session it runs in can read them, and
  [the vault]({HOME}/blob/main/docs/vault.md) describes each setup.

These files stay where the author keeps them. They leave the machine only as the author sends
them: in a built document, a submission, a repository the author pushes to, or through the
commands below.

Outside any project, the package keeps a record of each failure of its own, the newest
twenty, in a folder of the user's: the versions, the system's name, the command and the
names of its flags, the place in the code, and the error's message with paths, addresses,
secrets and authors' names taken out. Nothing is sent.
`MANUSCRIPT_GUARD_NO_REPORTS=1` records nothing.

The agent that follows the skills reads the project's files as it works, and what it reads
goes to the provider of its model, under that provider's terms. The plugin adds no other
recipient.

## What sends data

{{sends}}
## Reports of a fault

After a failure of the tool's own, or a check that got something wrong, the skills have the
agent offer `manuscript-guard report-issue`. It writes a report from the failure's record, or
from a short made-up text that shows the fault, and gives the address of manuscript-guard's
GitHub issue page with the report filled in. It sends nothing itself. The person reads and
edits the report, and only their own click on Submit posts it, publicly, under GitHub's
terms. The skills tell the agent never to put the manuscript's own sentences in it unasked.

## How long data is kept

The plugin's author receives only what a person posts as an issue, which stays public on
GitHub until it is deleted. Each service a command sends data to keeps it under its own
policy.

## Questions

Ask at [manuscript-guard's issues]({HOME}/issues).
For something that should not be public, use the private vulnerability reporting that
[SECURITY.md]({HOME}/blob/main/SECURITY.md) describes.
"""


def section(text: str, title: str) -> str:
    """The body of the README's `## title` section, up to the next heading of that level."""
    found = re.search(rf"^## {re.escape(title)}\n\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    if not found:
        raise SystemExit(f"plugin/README.md has no section `## {title}` to take")
    return found.group(1).strip() + "\n"


def manifest(full: dict) -> dict:
    """The edition's plugin.json: its own name, description and links, and what `KEPT` names
    of the full plugin's."""
    missing = [key for key in KEPT if key not in full]
    if missing:
        raise SystemExit(f"plugin/.claude-plugin/plugin.json has no {', '.join(missing)}")
    kept = {key: full[key] for key in KEPT}
    return {"name": NAME, "description": DESCRIPTION, **kept, **OWN_LINKS}


def marketplace(edition_manifest: dict) -> dict:
    """The edition's marketplace.json: one plugin, the folder it is in, with the owner and the
    category of this repository's marketplace."""
    market = json.loads(MARKETPLACE.read_text(encoding="utf-8"))
    (entry,) = [p for p in market["plugins"] if p.get("source") == "./plugin"]
    listed = {key: edition_manifest[key] for key in ("description", "version", "author")}
    return {
        "name": NAME,
        "owner": market["owner"],
        "metadata": {"description": "The skills of manuscript-guard, without its hooks."},
        "plugins": [
            {
                "name": NAME,
                "source": "./",
                **listed,
                "category": entry["category"],
                "homepage": HOME,
                "license": edition_manifest["license"],
            }
        ],
    }


def as_json(data: dict) -> bytes:
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def edition(release: str | None = None) -> dict[str, bytes]:
    """The edition's files by their path from its root. `release`, where given, has to be the
    version the plugin's manifest states: the tag and the commit it names agree."""
    full = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if release is not None and release != full.get("version"):
        raise SystemExit(f"the release is {release}, but plugin/.claude-plugin/plugin.json "
                         f"states {full.get('version')}")  # fmt: skip
    plugin_readme = (PLUGIN / "README.md").read_text(encoding="utf-8")
    skills, sends = (section(plugin_readme, title) for title in SHARED)
    own = manifest(full)
    files = {
        ".claude-plugin/plugin.json": as_json(own),
        ".claude-plugin/marketplace.json": as_json(marketplace(own)),
        ".claude-plugin/icon.png": (PLUGIN / ".claude-plugin" / "icon.png").read_bytes(),
        "LICENSE": (REPO / "LICENSE").read_bytes(),
        "README.md": README.format(skills=skills, sends=sends).encode("utf-8"),
        "PRIVACY.md": PRIVACY.format(sends=sends).encode("utf-8"),
    }
    for path in sorted((PLUGIN / "skills").rglob("*")):
        if path.is_file():
            files[path.relative_to(PLUGIN).as_posix()] = path.read_bytes()
    return files


def write(folder: Path, files: dict[str, bytes]) -> None:
    """Write `files` into `folder`, each as its bytes."""
    for name, data in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    parser.add_argument("--release", metavar="VERSION",
                        help="the release being written, which has to be the version the "
                             "plugin's manifest states")  # fmt: skip
    parser.add_argument("out", type=Path, help="the folder to write into, which must be empty")
    args = parser.parse_args(argv)
    if args.release is not None and not VERSION.fullmatch(args.release):
        parser.error(f"{args.release!r} is not a release's version, such as 0.2.560")
    if args.out.exists() and (not args.out.is_dir() or any(args.out.iterdir())):
        parser.error(f"{args.out} is not an empty folder")
    files = edition(args.release)
    write(args.out, files)
    version = json.loads(files[".claude-plugin/plugin.json"])["version"]
    print(f"wrote {NAME} {version} into {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
