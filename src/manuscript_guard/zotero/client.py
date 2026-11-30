"""Talking to a running Zotero through Better BibTeX.

Zotero's own local API is off by default, and turning it on is a step every user would have
to be talked through. Better BibTeX's JSON-RPC endpoint is available whenever BBT is
installed, returns CSL-JSON including citation keys, and can export a bibliography — which
is everything this toolkit needs.

Three practical notes, all learned the hard way:

* Zotero answers HTTP/1.0 with a close-delimited body. Some HTTP clients reject that
  outright ("the response ended prematurely"); `urllib` handles it, so this module uses it
  rather than anything more capable.
* Zotero must be running. Nothing here should be on the critical path of a build that has
  to work in CI, which is why the committed `.bib` exists.
* Never ask for the whole library. `item.search("")` serialises every item as CSL; on a
  library of 4,688 items it took 51 seconds, so a gate with a 20 second budget passed or
  failed depending on how busy Zotero was. The gate asks about the keys the manuscript cites
  and the items whose key is pinned, which takes well under a second (`lookup`). From
  Better BibTeX 8 a key is kept in Zotero's own Citation Key field rather than pinned in
  Extra, and `lookup` reads that from its version and its preferences.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import lru_cache

ENDPOINT = "http://127.0.0.1:23119/better-bibtex/json-rpc"
PING = "http://127.0.0.1:23119/connector/ping"
# Two budgets, because the two callers want opposite things.
#
# A gate must not stall a build: Zotero indexing a large library can leave a search
# unanswered for minutes, and a check that hangs is worse than one that says "I could not
# read Zotero, using the committed bibliography". An explicit `sync-bib` is the opposite —
# the author asked for it and will wait.
GATE_TIMEOUT = 20
LONG_TIMEOUT = 300

# A key is pinned by the line `Citation Key: xyz` in the item's Extra field. Better BibTeX
# hands Extra back as the CSL `note`, and on the way rewrites the field name to its CSL
# spelling, `citation-key: xyz`. Both spellings are the same pin.
PIN_LINE = re.compile(r"^\s*citation[ -]key\s*:\s*\S", re.IGNORECASE | re.MULTILINE)
# A Zotero search condition, which Better BibTeX's item.search accepts in place of a query
# string: every item whose Extra carries a pin. Zotero's "contains" ignores case.
PINNED_CONDITION = [["extra", "contains", "Citation Key:"]]


#: Set to anything but an empty string, the client opens no connection to Zotero: a ping is
#: unanswered and a call refused, as with Zotero closed. For a run that must not read the
#: library of the machine it is on, and every process it starts: the test suite sets it.
NO_ZOTERO = "MANUSCRIPT_GUARD_NO_ZOTERO"


def _urlopen(target, timeout: float):
    """`urllib.request.urlopen`, unless `NO_ZOTERO` is set."""
    if os.environ.get(NO_ZOTERO):
        raise urllib.error.URLError(f"{NO_ZOTERO} is set, so Zotero is not asked")
    return urllib.request.urlopen(target, timeout=timeout)


class ZoteroUnavailable(Exception):
    """Zotero is not running, or Better BibTeX is not answering."""


class ZoteroBusy(ZoteroUnavailable):
    """Zotero answered its ping, and Better BibTeX did not answer a call in the time given."""


class ZoteroRefused(ZoteroUnavailable):
    """Better BibTeX answered with an error: an unknown method, bad arguments, a duplicate.

    `error` is the JSON-RPC error object as it came, where there was one, so that a caller can
    tell "no library holds that key" from a refusal of another kind."""

    def __init__(self, message: str, error: object = None) -> None:
        super().__init__(message)
        self.error = error if isinstance(error, dict) else None

    @property
    def not_found(self) -> bool:
        """Better BibTeX's answer for a citation key no item carries: -32602, "<key> not
        found" (9.0.71, probed 2026-10-20)."""
        message = str((self.error or {}).get("message", ""))
        return (self.error or {}).get("code") == -32602 and message.endswith("not found")


@dataclass(frozen=True)
class Reference:
    citekey: str
    csl: dict

    @property
    def title(self) -> str:
        return str(self.csl.get("title", ""))

    @property
    def pinned(self) -> bool:
        """Whether the citation key is pinned in the item's Extra field, as Better BibTeX
        before 8 pins one (from 8 it keeps every key in Zotero's own field: `lookup`).

        An unpinned key is derived from metadata, so correcting an author's initials or a
        year silently renames it and breaks every citation that used it. BBT records a
        pinned key as `Citation Key: xyz` in Extra, which surfaces here in `note` as
        `citation-key: xyz`; either spelling counts.
        """
        return PIN_LINE.search(str(self.csl.get("note", ""))) is not None


@dataclass(frozen=True)
class Lookup:
    """What Zotero says about the keys a manuscript cites.

    `found` holds the keys that name exactly one item and `pinned` those of them whose key
    is pinned. `missing` holds the keys no item carries, and `ambiguous` the keys several
    items carry, with how many: Better BibTeX refuses to export such a key, so `sync-bib`
    stops on it.
    """

    found: frozenset[str] = frozenset()
    pinned: frozenset[str] = frozenset()
    missing: frozenset[str] = frozenset()
    ambiguous: dict[str, int] = field(default_factory=dict)

    @property
    def unpinned(self) -> frozenset[str]:
        return self.found - self.pinned


# Once Zotero has failed to answer, stop asking. A gate that retries a 20 second timeout
# for every check in a run turns a two second command into a two minute one, and the
# answer is not going to change within the process.
_unreachable = False


def available() -> bool:
    if _unreachable:
        return False
    try:
        with _urlopen(PING, timeout=5) as response:
            return response.status == 200
    except (urllib.error.URLError, OSError, ValueError):
        return False


def _timed_out(exc: BaseException) -> bool:
    reason = getattr(exc, "reason", exc)
    return isinstance(reason, TimeoutError) or "timed out" in str(reason)


def rpc(method: str, params, timeout: int = GATE_TIMEOUT) -> object:
    payload = json.dumps({"jsonrpc": "2.0", "method": method, "params": params, "id": 1})
    request = urllib.request.Request(
        ENDPOINT, data=payload.encode("utf-8"), headers={"Content-Type": "application/json"}
    )
    try:
        with _urlopen(request, timeout=timeout) as response:
            body = json.loads(response.read())
    except (urllib.error.URLError, OSError, ValueError) as exc:
        global _unreachable
        _unreachable = True
        if _timed_out(exc):
            # Zotero is up (the ping answered) but busy: say so, rather than asking whether
            # it is running, which sends the author to look for a problem that is not there.
            raise ZoteroBusy(
                f"Better BibTeX did not answer {method} within {timeout} s; Zotero is running "
                "but busy (indexing, syncing, or a very large request)"
            ) from exc
        raise ZoteroUnavailable(
            f"could not reach Better BibTeX at {ENDPOINT}: {exc}. Is Zotero running?"
        ) from exc
    if "error" in body:
        raise ZoteroRefused(f"Better BibTeX refused {method}: {body['error']}", body["error"])
    return body.get("result")


@lru_cache(maxsize=4)
def library(timeout: int = GATE_TIMEOUT) -> dict[str, Reference]:
    """Every item that has a citation key, indexed by key.

    Slow on a real library (see the module docstring): the gate uses `lookup` instead, and
    falls back to this only when Better BibTeX is too old to answer `lookup`'s questions.
    """
    result = rpc("item.search", [""], timeout=timeout)
    if not isinstance(result, list):
        raise ZoteroUnavailable("item.search did not return a list")
    found: dict[str, Reference] = {}
    for item in result:
        key = item.get("citation-key")
        if key:
            found[key] = Reference(citekey=key, csl=item)
    return found


#: From this major version Better BibTeX keeps every key in Zotero's own Citation Key field
#: and writes no pin in Extra: "keys are always pinned now. Zotero doesn't have a place I
#: can store whether a key is pinned or not" (its 8.0.0 changelog). On Zotero 9.0.6 with
#: 9.0.77, a key pinned from the menu left Extra empty, and `api.ready` answered
#: {"zotero": "9.0.6", "betterbibtex": "9.0.77"} (2026-11-06).
ALWAYS_PINNED_FROM = 8
#: The preference under which Better BibTeX gives an item a new key when its metadata
#: changes, as its JSON export lists it among `config.preferences` (9.0.77, off there).
RESET_ON_CHANGE = "resetKeyOnChange"


def keys_always_pinned(timeout: int, sample: str) -> bool:
    """Whether the running Better BibTeX keeps every key as a pinned one: 8 or later, by its
    version as `api.ready` gives it, and not set to give a key anew when its item changes,
    by its preferences as an export of `sample`, a key it holds, gives them. False where it
    gives no version or no preferences, which holds the keys to Extra."""
    try:
        ready = rpc("api.ready", [], timeout=timeout)
    except ZoteroRefused:
        return False
    version = str(ready.get("betterbibtex", "")) if isinstance(ready, dict) else ""
    major = re.match(r"\d+", version)
    if major is None or int(major.group(0)) < ALWAYS_PINNED_FROM:
        return False
    preferences = _preferences(sample, timeout)
    return preferences is not None and preferences.get(RESET_ON_CHANGE) is False


def _preferences(sample: str, timeout: int) -> dict | None:
    """Better BibTeX's preferences, from its JSON export of one item; None where the export
    is refused or holds none."""
    try:
        exported = rpc("item.export", [[sample], "BetterBibTeX JSON"], timeout=timeout)
        if isinstance(exported, list) and exported:  # as `export` reads it too
            exported = exported[0]
        preferences = json.loads(str(exported))["config"]["preferences"]
    except (ZoteroRefused, ValueError, KeyError, TypeError):
        return None
    return preferences if isinstance(preferences, dict) else None


def _pinned_keys(timeout: int) -> frozenset[str]:
    """The keys of every item whose citation key is pinned, from one condition search."""
    result = rpc("item.search", [PINNED_CONDITION], timeout=timeout)
    if not isinstance(result, list):
        raise ZoteroRefused("item.search with a condition did not return a list")
    return frozenset(
        item["citation-key"]
        for item in result
        if item.get("citation-key") and Reference(item["citation-key"], item).pinned
    )


USER_LIBRARY = 1  # Zotero's own library; group libraries have other IDs
#: What Better BibTeX's search calls the user's own library (9.0.71, probed 2026-11-30).
OWN_LIBRARY = "My Library"


def _resolve(keys: list[str], library_id: int | None, timeout: int) -> tuple[set, dict]:
    """One `item.pandoc_filter` call: the keys it resolved, and its count for the rest.

    Better BibTeX reports a key it cannot resolve with the number of items carrying it: 0
    for none, 2 or more for a duplicate.
    """
    params: list = [keys, True] if library_id is None else [keys, True, library_id]
    result = rpc("item.pandoc_filter", params, timeout=timeout)
    if not isinstance(result, dict):
        raise ZoteroRefused("item.pandoc_filter did not return an object")
    resolved = set((result.get("items") or {}).keys()) & set(keys)
    counts = {str(k): int(v) for k, v in (result.get("errors") or {}).items()}
    return resolved, counts


def _group_libraries(timeout: int) -> list[int]:
    try:
        groups = rpc("user.groups", [], timeout=timeout)
    except ZoteroRefused:
        return []
    return [
        g["id"]
        for g in (groups if isinstance(groups, list) else [])
        if isinstance(g, dict) and g.get("id") not in (None, USER_LIBRARY)
    ]


@lru_cache(maxsize=8)
def lookup(citekeys: tuple[str, ...], timeout: int = GATE_TIMEOUT) -> Lookup:
    """Resolve the cited keys and say which are pinned, without reading the whole library.

    `item.pandoc_filter`, the call Better BibTeX's own pandoc filter makes, resolves the keys
    in the user's library; the keys it cannot find there are asked of each group library in
    turn. Pinning comes from a single search for items whose Extra holds a pin, or, from
    Better BibTeX 8 on, from its version and preferences (`keys_always_pinned`). The number
    of calls depends on the number of libraries, never on the number of keys: a first
    version searched for each unresolved key separately, and a manuscript citing 3,000 keys
    that Zotero did not hold kept a check waiting for twenty minutes.
    """
    keys = tuple(sorted(set(citekeys)))
    if not keys:
        return Lookup()
    try:
        found, counts = _resolve(list(keys), None, timeout)
        # A key of the user's own library to read the preferences by: the export is asked of
        # that library, and the preferences are the same whichever item gives them.
        sample = min(found) if found else None
        unresolved = sorted(k for k, n in counts.items() if n == 0)
        for library_id in _group_libraries(timeout) if unresolved else []:
            more, more_counts = _resolve(unresolved, library_id, timeout)
            found |= more
            counts.update({k: n for k, n in more_counts.items() if n > 1})
            unresolved = sorted(k for k, n in more_counts.items() if n == 0)
            if not unresolved:
                break
        always = sample is not None and keys_always_pinned(timeout, sample)
        pinned = frozenset(found) if always else _pinned_keys(timeout)
    except ZoteroRefused:
        # A Better BibTeX without item.pandoc_filter or condition searches: fall back to
        # the whole library, which is slow but gives the same answers.
        index = library(timeout)
        in_index = frozenset(k for k in keys if k in index)
        always = bool(in_index) and keys_always_pinned(timeout, min(in_index))
        return Lookup(
            found=in_index,
            pinned=frozenset(k for k in in_index if always or index[k].pinned),
            missing=frozenset(keys) - in_index,
        )
    ambiguous = {k: n for k, n in counts.items() if n > 1 and k not in found}
    # Keys pandoc_filter neither returned nor reported count as unresolved rather than pass.
    missing = set(keys) - found - set(ambiguous)
    return Lookup(
        found=frozenset(found),
        pinned=frozenset(found) & pinned,
        missing=frozenset(missing),
        ambiguous=ambiguous,
    )


#: What a live build needs, and the first of them that is missing (`readiness`).
READY = "ready"
NOT_RUNNING = "not-running"
NO_BETTER_BIBTEX = "no-better-bibtex"
BUSY = "busy"
KEYS_MISSING = "keys-missing"
#: How long the readiness probe waits for Zotero's ping and Better BibTeX's first answer: a
#: build asks before it runs, and a closed Zotero refuses the connection at once.
PROBE_TIMEOUT = 5


@dataclass(frozen=True)
class Readiness:
    """Whether a live build would get a Zotero field for every citation, and if not, why.

    `state` is the first thing missing, in the order a build needs them: Zotero running
    (`NOT_RUNNING`), Better BibTeX answering in it (`NO_BETTER_BIBTEX`, or `BUSY` where it
    did not answer in time), and every cited key in the library (`KEYS_MISSING`, with the
    keys no item carries and those several carry)."""

    state: str
    missing: tuple[str, ...] = ()
    ambiguous: tuple[str, ...] = ()
    detail: str = ""

    @property
    def ready(self) -> bool:
        return self.state == READY


def _ping(timeout: int) -> bool:
    """Zotero's own ping, asked again whatever an earlier call of this run met."""
    try:
        with _urlopen(PING, timeout=timeout) as response:
            return response.status == 200
    except (urllib.error.URLError, OSError, ValueError):
        return False


def readiness(citekeys, timeout: int = PROBE_TIMEOUT) -> Readiness:
    """What a live build of a document citing `citekeys` would meet, asked of Zotero now.

    Read-only: the ping, Better BibTeX's `api.ready`, and `lookup` of the keys. A Better
    BibTeX too old for `api.ready` still answers, and is read as answering."""
    if not _ping(timeout):
        return Readiness(NOT_RUNNING)
    try:
        rpc("api.ready", [], timeout=timeout)
    except ZoteroBusy as exc:
        return Readiness(BUSY, detail=str(exc))
    except ZoteroRefused:
        pass
    except ZoteroUnavailable as exc:
        return Readiness(NO_BETTER_BIBTEX, detail=str(exc))
    keys = tuple(sorted(set(citekeys)))
    if not keys:
        return Readiness(READY)
    try:
        found = lookup(keys)
    except ZoteroBusy as exc:
        return Readiness(BUSY, detail=str(exc))
    except ZoteroUnavailable as exc:
        return Readiness(NO_BETTER_BIBTEX, detail=str(exc))
    if found.missing or found.ambiguous:
        return Readiness(KEYS_MISSING, missing=tuple(sorted(found.missing)),
                         ambiguous=tuple(sorted(found.ambiguous)))  # fmt: skip
    return Readiness(READY)


def export(citekeys: list[str], translator: str = "biblatex") -> str:
    """A bibliography for the given keys, as text.

    Written to `literature/references.bib` and committed, so that a build works for a
    co-author who has no Zotero, and in CI where there is certainly none.
    """
    result = rpc("item.export", [sorted(citekeys), translator], timeout=LONG_TIMEOUT)
    if isinstance(result, str):
        return result
    if isinstance(result, list) and result and isinstance(result[0], str):
        return result[0]
    raise ZoteroUnavailable(f"item.export returned {type(result).__name__}, expected text")


@dataclass(frozen=True)
class Attachment:
    """One attachment of an item, as Better BibTeX's `item.attachments` describes it.

    `path` is where Zotero keeps the file on this computer, or None for a link to a page or an
    attachment with no file. It names the file Zotero would open, which need not be there: a
    library synced to download files as they are needed holds, for a file never opened here,
    only Zotero's text of it. `item` is Zotero's key of the attachment, read from its
    `zotero://` link; it names the attachment and no place on any computer.
    """

    path: str | None
    item: str | None


_ATTACHMENT_KEY = re.compile(r"/items/([A-Z0-9]{8})$")


@lru_cache(maxsize=1)
def _groups(timeout: int) -> tuple[int, ...]:
    return tuple(_group_libraries(timeout))


def attachments_in(library: str, citekey: str, timeout: int = LONG_TIMEOUT) -> list[Attachment]:
    """The attachments of the item a citation key names in the library of this name, as
    `item.search` names the library of each item it gives (9.0.71, probed 2026-11-30). Empty
    where Better BibTeX refuses: another library's item of that key is another item."""
    try:
        result = rpc("item.attachments", [citekey, library], timeout=timeout)
    except ZoteroRefused:
        return []
    return [_attachment(one) for one in (result if isinstance(result, list) else [])
            if isinstance(one, dict)]  # fmt: skip


def attachments(citekey: str, timeout: int = LONG_TIMEOUT) -> list[Attachment] | None:
    """The attachments of the item a citation key names, or None where no library holds it.

    The user's own library is asked first, then each group library, as `lookup` does: Better
    BibTeX looks a key up in one library at a time. Its answer is a list of `{open, path}`,
    `path` being `false` where there is no file, or null for an item with no attachment
    (9.0.71, probed 2026-10-20)."""
    for library_id in _libraries(timeout):
        params: list = [citekey] if library_id is None else [citekey, library_id]
        try:
            result = rpc("item.attachments", params, timeout=timeout)
        except ZoteroRefused as refused:
            if refused.not_found:
                continue
            raise
        if result is None:
            return []
        if not isinstance(result, list) or not all(isinstance(a, dict) for a in result):
            raise ZoteroRefused("item.attachments did not return a list of attachments")
        return [_attachment(a) for a in result]
    return None


def same_doi(doi: str, timeout: int = LONG_TIMEOUT) -> list[Reference]:
    """The items whose DOI field holds `doi`, in any case, bare or in an address that spells it
    as it is: a work saved twice is two items, each with a citation key of its own. Empty where
    this Better BibTeX takes no condition.

    The search is of the DOI field, where "is" minds the case and "contains" does not (9.0.71,
    probed 2026-11-30), and each item it gives is held to the whole DOI."""
    from manuscript_guard.gates.identifiers import doi_of

    wanted = doi_of({"doi": doi})
    if wanted is None:
        return []
    try:
        result = rpc("item.search", [[["DOI", "contains", wanted]]], timeout=timeout)
    except ZoteroRefused:
        return []
    return [Reference(str(item["citation-key"]), item)
            for item in (result if isinstance(result, list) else [])
            if isinstance(item, dict) and item.get("citation-key")
            and doi_of({"doi": str(item.get("DOI") or "")}) == wanted]  # fmt: skip


def holding_library(citekey: str, names: frozenset[str],
                    timeout: int = LONG_TIMEOUT) -> str | None:  # fmt: skip
    """The library `attachments` is answered by for this key, by its name: the user's own, else
    the first group library that holds the key; `names` are the libraries the search named. None
    where the one that holds it is not among them."""
    for library_id in _libraries(timeout):
        params: list = [citekey] if library_id is None else [citekey, library_id]
        try:
            rpc("item.attachments", params, timeout=timeout)
        except ZoteroRefused as refused:
            if refused.not_found:
                continue
            raise
        if library_id is None:
            return OWN_LIBRARY
        return next((name for name in _group_names(timeout).get(library_id, ())
                     if name in names), None)  # fmt: skip
    return None


def _group_names(timeout: int) -> dict[int, tuple[str, ...]]:
    """Each group library's name by its id; a name two of them have names neither."""
    try:
        groups = rpc("user.groups", [], timeout=timeout)
    except ZoteroRefused:
        return {}
    listed = [(one["id"], str(one.get("name") or ""))
              for one in (groups if isinstance(groups, list) else [])
              if isinstance(one, dict) and "id" in one]  # fmt: skip
    names = [name for _id, name in listed]
    return {id_: (name,) for id_, name in listed if name and names.count(name) == 1}


def _libraries(timeout: int) -> Iterator[int | None]:
    """The user's own library (None: Better BibTeX's default), then the group libraries,
    which are asked for only once a key is not in the user's own."""
    yield None
    yield from _groups(timeout)


def _attachment(answer: dict) -> Attachment:
    path = answer.get("path")
    found = _ATTACHMENT_KEY.search(str(answer.get("open") or ""))
    return Attachment(
        path=path if isinstance(path, str) and path.strip() else None,
        item=found.group(1) if found else None,
    )


def reset_cache() -> None:
    global _unreachable
    _unreachable = False
    library.cache_clear()
    lookup.cache_clear()
    _groups.cache_clear()
