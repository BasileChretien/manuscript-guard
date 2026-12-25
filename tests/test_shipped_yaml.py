"""The YAML files the package ships under `data/` are read with libyaml's safe loader where
PyYAML has it (`shipped.py`), and that loader gives the same objects as PyYAML's own."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

import manuscript_guard
from manuscript_guard.shipped import shipped_yaml

SRC = Path(manuscript_guard.__file__).parent
DATA = SRC / "data"
SHIPPED = sorted(DATA.glob("*.yaml"))

needs_libyaml = pytest.mark.skipif(
    not getattr(yaml, "__with_libyaml__", False), reason="PyYAML was built without libyaml"
)


def _typed(value: object) -> object:
    """`value` with the type of every scalar in it, so that 1 is not taken for 1.0 or True."""
    if isinstance(value, dict):
        return {_typed(key): _typed(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_typed(item) for item in value]
    return (type(value).__name__, value)


def _loaders(monkeypatch: pytest.MonkeyPatch) -> list[type]:
    """The loader of each `yaml.load` call from here on."""
    used: list[type] = []
    real = yaml.load

    def load(stream, Loader):  # noqa: N803 - PyYAML's name
        used.append(Loader)
        return real(stream, Loader=Loader)

    monkeypatch.setattr(yaml, "load", load)
    return used


def test_the_package_ships_yaml_files() -> None:
    assert len(SHIPPED) >= 20


@needs_libyaml
@pytest.mark.parametrize("path", SHIPPED, ids=[path.name for path in SHIPPED])
def test_a_shipped_file_reads_the_same_with_libyaml(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    fast = yaml.load(text, Loader=yaml.CSafeLoader)
    assert _typed(fast) == _typed(yaml.load(text, Loader=yaml.SafeLoader))


@needs_libyaml
def test_a_shipped_file_is_read_with_libyaml(monkeypatch: pytest.MonkeyPatch) -> None:
    used = _loaders(monkeypatch)
    shipped_yaml(DATA / "terms.yaml")
    assert used == [yaml.CSafeLoader]


def test_without_libyaml_a_shipped_file_is_read_with_pyyaml_s_own(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = DATA / "terms.yaml"
    expected = yaml.safe_load(path.read_text(encoding="utf-8"))
    monkeypatch.delattr(yaml, "CSafeLoader", raising=False)
    used = _loaders(monkeypatch)
    assert shipped_yaml(path) == expected
    assert used == [yaml.SafeLoader]


#: Run in a process of its own, since each reader keeps what it read: a check of the project
#: in argv[1] where one is given, then each reader named after it ("module:function"). Prints,
#: as JSON, the files under `data/` each loader parsed.
_SPY = """
import importlib
import json
import sys
from pathlib import Path

import yaml

import manuscript_guard

data = Path(manuscript_guard.__file__).parent / "data"
shipped = {path.read_text(encoding="utf-8"): path.name for path in data.glob("*.yaml")}
read = {"pure": set(), "libyaml": set()}


def spy(loader, said):
    real = loader.__init__

    def spied(self, stream):
        if isinstance(stream, str) and stream in shipped:
            read[said].add(shipped[stream])
        real(self, stream)

    loader.__init__ = spied


spy(yaml.SafeLoader, "pure")
spy(yaml.CSafeLoader, "libyaml")
project, readers = sys.argv[1], sys.argv[2:]
if project:
    from manuscript_guard.running import gate_run

    gate_run(Path(project))
for reader in readers:
    module, name = reader.split(":")
    getattr(importlib.import_module(module), name)()
print(json.dumps({said: sorted(files) for said, files in read.items()}))
"""

#: Every reader of a file under `data/` that reads nothing else, each called without
#: arguments.
READERS = (
    "manuscript_guard.auditing.letter:sentences",
    "manuscript_guard.auditing.undefined:_list",
    "manuscript_guard.author_questions:table",
    "manuscript_guard.claims:read_lists",
    "manuscript_guard.classify:_shipped",
    "manuscript_guard.communicate.checking:channels",
    "manuscript_guard.contracts.models:_listed",
    "manuscript_guard.currency.novelty:rules",
    "manuscript_guard.currency.novelty:nothing_left_out",
    "manuscript_guard.gates.analyses_named:methods",
    "manuscript_guard.gates.design:_table",
    "manuscript_guard.gates.disclosures:_data",
    "manuscript_guard.gates.figure_bars:rules",
    "manuscript_guard.gates.figure_estimates:rules",
    "manuscript_guard.gates.figure_source:load_vocabulary",
    "manuscript_guard.gates.language:_shipped",
    "manuscript_guard.gates.language:_statistical",
    "manuscript_guard.gates.writing:load_rules",
    "manuscript_guard.hidden.words:rules",
    "manuscript_guard.methods_review:standards_table",
    "manuscript_guard.panel.terms:recorded",
    "manuscript_guard.stats.interval_words:words",
)

#: The shipped files read by the reader of an author's file, which reads them as it reads
#: theirs: the hierarchy of evidence, which paper.yaml may name a project's own in place of.
READ_AS_AUTHORS = {"evidence_hierarchies.yaml"}


def _parsed(project: Path | None, *readers: str) -> dict[str, set[str]]:
    done = subprocess.run([sys.executable, "-c", _SPY, str(project or ""), *readers],
                          capture_output=True, text=True, encoding="utf-8",
                          env={**os.environ}, timeout=600)  # fmt: skip
    assert done.returncode == 0, done.stderr[-2000:]
    return {said: set(files) for said, files in json.loads(done.stdout).items()}


@needs_libyaml
def test_every_shipped_file_is_parsed_with_libyaml_by_its_reader() -> None:
    parsed = _parsed(None, *READERS)
    assert parsed["pure"] == set()
    assert parsed["libyaml"] == {path.name for path in SHIPPED} - READ_AS_AUTHORS


@needs_libyaml
def test_a_check_parses_no_shipped_file_with_pyyaml_s_own_loader(project: Path) -> None:
    assert _parsed(project)["pure"] - READ_AS_AUTHORS == set()
