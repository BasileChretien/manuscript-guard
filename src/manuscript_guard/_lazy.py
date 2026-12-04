"""Names that are imported when they are first used.

`manuscript-guard --version`, `--help` and the small commands read no gate, and importing
every gate before answering them is most of what they wait for. Two ways to put an import
off are here, and both leave the name where it was:

- `attribute_loader` gives a package the `__getattr__` of PEP 562, so that
  `from package import name` imports the one submodule that holds `name`;
- `bind` puts a stand-in for a function in a module's globals. The first call, or the first
  attribute read, imports the function and puts it in the stand-in's place.

A stand-in is for a callable. A constant, or a class named in an `except`, is imported as
usual: nothing stands in for those.
"""

from __future__ import annotations

import importlib
from collections.abc import Callable, Mapping
from typing import Any


class Lazy:
    """A stand-in for `module.name`, which it imports when called or read."""

    __slots__ = ("_module", "_name", "_namespace")

    def __init__(self, module: str, name: str, namespace: dict[str, Any]) -> None:
        self._module = module
        self._name = name
        self._namespace = namespace

    def _load(self) -> Any:
        real = getattr(importlib.import_module(self._module), self._name)
        # Whoever replaced the stand-in meanwhile (a test's monkeypatch) keeps their value.
        if self._namespace.get(self._name) is self:
            self._namespace[self._name] = real
        return real

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        return self._load()(*args, **kwargs)

    def __getattr__(self, attribute: str) -> Any:
        return getattr(self._load(), attribute)

    def __repr__(self) -> str:
        return f"<lazy {self._module}.{self._name}>"


def bind(namespace: dict[str, Any], homes: Mapping[str, tuple[str, ...]]) -> None:
    """Put a stand-in in `namespace` for each name of `homes`, a module to its names."""
    for module, names in homes.items():
        for name in names:
            namespace[name] = Lazy(module, name, namespace)


def attribute_loader(
    package: str, namespace: dict[str, Any], homes: Mapping[str, tuple[str, ...]]
) -> Callable[[str], Any]:
    """The `__getattr__` of `package`, whose `homes` name each submodule's names."""
    where = {name: module for module, names in homes.items() for name in names}

    def __getattr__(name: str) -> Any:
        try:
            module = where[name]
        except KeyError:
            raise AttributeError(f"module {package!r} has no attribute {name!r}") from None
        value = getattr(importlib.import_module(module), name)
        namespace[name] = value
        return value

    return __getattr__
