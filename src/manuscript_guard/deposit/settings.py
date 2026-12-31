"""What `set` may write under `package` of `paper.yaml`, held to what it names.

The licence is one the SPDX License List holds, spelt as the list spells it; an input is one the
analysis declared it read, and not one it declared restricted, which no list lets go; and the DOI
is a DOI, without the resolver a repository's page gives it with. In a file typed by hand, `package`
refuses an input no analysis declares or one declared restricted, and withholds another name of
such a file (`plan.py`), and G4 refuses a test DOI: here each is said before the file is written.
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
        if word == OWN_LICENCE:
            raise Refused(f"`{OWN_LICENCE}` takes a name of your own after it, as "
                          f"{OWN_LICENCE}our-terms")  # fmt: skip
        one = word if word.startswith(OWN_LICENCE) else spdx.listed(word)
        if one is None:
            raise Refused(f"`package.licence` cannot be {word!r}: the SPDX License List "
                          "(https://spdx.org/licenses/) holds no such identifier; it writes "
                          "them as MIT, Apache-2.0 or CC-BY-4.0")  # fmt: skip
        named.append(one)
    _once(named)
    return named[0] if len(named) == 1 else named


def shared(root: Path, paths: list[str]) -> list[str]:
    """Each input of the project at `root` that may be deposited, as its analysis named it. None is
    added while a results file is not read, since that file may declare it restricted."""
    from manuscript_guard.contracts import ContractError, load_project, load_results
    from manuscript_guard.contracts.results import FRAGMENT_GLOB
    from manuscript_guard.deposit.plan import settings, share_refused

    if not paths:
        return []
    try:
        project, _report = load_project(root)
        results, read = load_results(project.path("results"))
    except ContractError as exc:
        raise Refused(f"what the analysis read cannot be had: {exc}") from exc
    taken = {fragment.path for fragment in results.fragments}
    left = [file.name for file in sorted(project.path("results").glob(FRAGMENT_GLOB))
            if file not in taken]  # fmt: skip
    now = settings(project).get("share")
    said = [one for one in now if isinstance(one, str)] if isinstance(now, list) else []
    listed = {share_refused(root, results, one)[0] for one in said}
    named = []
    for path in paths:
        one, why = share_refused(root, results, path)
        if why is not None:
            unread = ("" if read.ok else ". `manuscript-guard check` says which results file "
                      "could not be read, and it may be the one that names it")  # fmt: skip
            raise Refused(f"`package.share` cannot list {path}: {why}{unread}")
        if left and one not in listed:
            raise Refused(f"`package.share` cannot list {path} yet: {', '.join(left)} could not "
                          "be read, and may declare it restricted; `manuscript-guard check` says "
                          "what is wrong with it")  # fmt: skip
        named.append(one)
    _once(named)
    return named


def request(written: str) -> str:
    """How to obtain what is withheld, where it says something."""
    from manuscript_guard.deposit.plan import says_something

    if not says_something(written):
        raise Refused(f"`package.request` cannot be {written!r}, which says nothing: it is who to "
                      "apply to, and on what terms")  # fmt: skip
    return written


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


__all__ = ["OWN_LICENCE", "doi", "licence", "not_a_test", "request", "shared"]
