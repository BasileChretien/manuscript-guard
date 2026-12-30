"""What `set` may write under `package` of `paper.yaml`, held to what it names.

The licence is one the SPDX License List holds, spelt as the list spells it; an input is one the
analysis declared it read, and not one it declared restricted, which no list lets go; and the DOI
is a DOI, without the resolver a repository's page gives it with. `package` refuses the first two
of a file typed by hand as well (`plan.py`), and G4 a test DOI: here each is said before the file
is written.
"""

from __future__ import annotations

import re
from pathlib import Path

from manuscript_guard import spdx
from manuscript_guard.contracts._schema import load_schema
from manuscript_guard.paper_edit import TEST_PREFIX, Refused

#: What a licence of one's own is named, which no list holds.
OWN_LICENCE = "LicenseRef-"


def licence(words: list[str]) -> str | list[str]:
    """The licence, or each of them where the code and the data are under two."""
    if not words:
        raise Refused("`package.licence` takes the licence's SPDX identifier, or each of them "
                      "where there are two: `MIT`, or `MIT CC-BY-4.0`")  # fmt: skip
    named = []
    for word in words:
        one = word if word.startswith(OWN_LICENCE) else spdx.listed(word)
        if one is None:
            raise Refused(f"`package.licence` cannot be {word!r}: the SPDX License List "
                          "(https://spdx.org/licenses/) holds no such identifier; it writes "
                          "them as MIT, Apache-2.0 or CC-BY-4.0")  # fmt: skip
        named.append(one)
    _once(named)
    return named[0] if len(named) == 1 else named


def shared(root: Path, paths: list[str]) -> list[str]:
    """Each input of the project at `root` that may be deposited, as its analysis named it."""
    from manuscript_guard.contracts import ContractError, load_project, load_results
    from manuscript_guard.deposit.plan import share_refused

    if not paths:
        return []
    try:
        project, _report = load_project(root)
        results, read = load_results(project.path("results"))
    except ContractError as exc:
        raise Refused(f"what the analysis read cannot be had: {exc}") from exc
    named = []
    for path in paths:
        one, why = share_refused(results, path)
        if why is not None:
            unread = ("" if read.ok else ". `manuscript-guard check` says which results file "
                      "could not be read, and it may be the one that names it")  # fmt: skip
            raise Refused(f"`package.share` cannot list {path}: {why}{unread}")
        named.append(one)
    _once(named)
    return named


def doi(written: str) -> str:
    """The DOI, without the resolver or the `doi:` it is given with."""
    from manuscript_guard.gates.identifiers import normal_doi

    found = normal_doi(written)
    pattern = load_schema("paper")["properties"]["package"]["properties"]["doi"]["pattern"]
    if not re.search(pattern, found):
        raise Refused(f"`package.doi` cannot be {written!r}: a DOI reads as "
                      "10.5281/zenodo.1234567, alone or as its https://doi.org/ link")  # fmt: skip
    not_a_test(found)
    return found


def not_a_test(found: str) -> None:
    """Refuse a DOI of the prefix DataCite keeps for tests."""
    if found.lower().startswith(TEST_PREFIX):
        raise Refused(f"{found} is a test DOI, which Zenodo's sandbox mints and no reader can "
                      "resolve; it is never written as the package's")  # fmt: skip


def _once(named: list[str]) -> None:
    twice = sorted({one for one in named if named.count(one) > 1})
    if twice:
        raise Refused(f"{', '.join(twice)} is given twice")


__all__ = ["OWN_LICENCE", "doi", "licence", "not_a_test", "shared"]
