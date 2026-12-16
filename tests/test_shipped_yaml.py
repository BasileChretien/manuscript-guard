"""The YAML files the package ships under `data/` are read with libyaml's safe loader where
PyYAML has it (`shipped.py`), and that loader gives the same objects as PyYAML's own."""

from __future__ import annotations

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


#: A check of the project in argv[1], which prints every file under `data/` it parsed with
#: PyYAML's own loader. In a process of its own, since each reader keeps what it read.
_SPY = """
import sys
from pathlib import Path

import yaml

import manuscript_guard

data = Path(manuscript_guard.__file__).parent / "data"
shipped = {path.read_text(encoding="utf-8"): path.name for path in data.glob("*.yaml")}
read = set()
real = yaml.SafeLoader.__init__


def spied(self, stream):
    if isinstance(stream, str) and stream in shipped:
        read.add(shipped[stream])
    real(self, stream)


yaml.SafeLoader.__init__ = spied

from manuscript_guard.running import gate_run

gate_run(Path(sys.argv[1]))
print("\\n".join(sorted(read)))
"""


#: The shipped files read by the reader of an author's file, which reads them as it reads
#: theirs: the hierarchy of evidence, which paper.yaml may name a project's own in place of.
READ_AS_AUTHORS = {"evidence_hierarchies.yaml"}


@needs_libyaml
def test_a_check_parses_no_shipped_file_with_pyyaml_s_own_loader(project: Path) -> None:
    done = subprocess.run([sys.executable, "-c", _SPY, str(project)], capture_output=True,
                          text=True, encoding="utf-8", env={**os.environ}, timeout=600)  # fmt: skip
    assert done.returncode == 0, done.stderr[-2000:]
    assert set(done.stdout.split()) - READ_AS_AUTHORS == set()
