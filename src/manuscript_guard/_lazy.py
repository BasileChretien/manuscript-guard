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

A name put off is not imported until it is used, so a name that moved in its home would fail
only then, at the first call of whoever runs the command that needs it. `load_all` imports
every name put off so far, for a test to do the import first.
"""

from __future__ import annotations

import importlib
from collections.abc import Callable, Mapping
from functools import partial
from typing import Any

#: Every name put off in this process, as (the module that holds it, its home, the name,
#: what loads it as its first use would): what `load_all` loads.
_PUT_OFF: list[tuple[str, str, str, Callable[[], Any]]] = []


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
    holder = namespace.get("__name__", "?")
    for module, names in homes.items():
        for name in names:
            stand_in = namespace[name] = Lazy(module, name, namespace)
            _PUT_OFF.append((holder, module, name, stand_in._load))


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

    for module, names in homes.items():
        _PUT_OFF.extend((package, module, name, partial(__getattr__, name)) for name in names)
    return __getattr__


def load_all() -> list[str]:
    """Load every name put off so far, as its first use would, and say each that failed.

    The `EAGER_IMPORT` of scientific-python's lazy-loader, made a call rather than a switch
    read at import, which would import a module's homes while that module is half imported.
    A test imports every module that puts a name off and calls this, so that a name moved or
    renamed in its home fails in CI and not at a user's first call.
    """
    failed = []
    for holder, home, name, load in list(_PUT_OFF):
        try:
            load()
        except Exception as exc:  # whatever stops the import, said, and the next one tried
            failed.append(f"{holder}.{name}, from {home}: {type(exc).__name__}: {exc}")
    return failed
