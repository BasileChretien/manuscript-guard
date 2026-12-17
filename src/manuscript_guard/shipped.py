"""Reading the YAML files the package ships: its word lists, rules and tables under `data/`.

PyYAML parses in Python unless it was built with libyaml, whose parser is written in C. The
21 YAML files under `data/` took 1.39 s of CPU to parse with PyYAML's own loader and 0.09 s
with libyaml's, and a `check` of a typical paper parsed a dozen of them, about a second of
its fourteen.

A file an author writes (paper.yaml, the records, a sidecar) is read with PyYAML's own
loader as before: what its readers say of a mistake in one was written against that
loader's errors. So is `data/evidence_hierarchies.yaml`, whose reader reads a project's own
hierarchy too.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from importlib.resources.abc import Traversable
    from pathlib import Path


def shipped_yaml(source: Path | Traversable) -> Any:
    """The YAML file `source`, one the package ships, read with libyaml's safe loader where
    PyYAML has it and with PyYAML's own where it has not. Both give equal objects for every
    file the package ships (`tests/test_shipped_yaml.py`)."""
    import yaml

    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    return yaml.load(source.read_text(encoding="utf-8"), Loader=loader)
