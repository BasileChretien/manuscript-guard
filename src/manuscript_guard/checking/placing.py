"""Where each item a co-author's page asks about stands in the paper, for its reading view.

DESIGN.md, "A co-author reads the paper where its checks are": a sentence the page asks about
is marked where it is in its paragraph, and selecting it opens the item. Each item's sentences
are found again as their producer found them, by the same cut and the same words
(`produce._sentences_of` and `_without_bindings`; for the Methods, G9's claims and
`methods.bound`), so a passage marked is the item's own, never one that only reads like it.

The mark is a span around the passage, put in the text the view renders, and only where pandoc
reads the file the same with the marks as without them: the paragraph a mark would change loses
its marks, and an item none of whose passages is marked is listed with the reason. Where an item
stands is no part of its digest, as its line is not: an answer keeps its meaning when the text
above its sentence moves.
"""

from __future__ import annotations

import difflib
import heapq
import itertools
import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

#: The class of a passage the page asks about, which names it in `data-said`.
SAID = "mg-said"
#: How an anchor starts, lengthened where a file holds it (`_prefix`).
_PREFIX = "mgsaid"
#: Why an item is not marked in the paper.
NOT_FOUND = "its sentence is not where the item says, in the manuscript as it stands"
READ_OTHERWISE = "pandoc would read its paragraph otherwise with the mark"
UNTRACED = ("pandoc would read its file otherwise with the marks, and the view could not tell "
            "which mark changed it")  # fmt: skip
UNREAD = "pandoc did not read its file, or not in time"
#: How many times the marks a file's reading names are taken out before the rest are read
#: once more, and left out where the file still reads otherwise.
_ATTEMPTS = 2


@dataclass(frozen=True)
class Place:
    """A passage of one manuscript file the view marks: the items that ask about it, and what it
    rests on, as the indexes of the `Rest`s given (`checking/resting.py`)."""

    anchor: str
    path: Path
    start: int
    end: int
    items: tuple[str, ...]
    rests: tuple[int, ...] = ()


@dataclass(frozen=True)
class Rest:
    """What a passage of one manuscript file rests on, as the page shows it, and where it is:
    `record` is the page's (`checking/resting.py`)."""

    path: Path
    start: int
    end: int
    record: dict


@dataclass(frozen=True)
class Placing:
    """The passages marked, and each item with sentences none of which is, with why."""

    places: tuple[Place, ...] = ()
    unplaced: tuple[tuple[str, str], ...] = ()

    def inserts(self) -> dict[Path, list[tuple[int, tuple, str]]]:
        """What `annotate` puts in each file's text: an opening bracket at each passage's start
        and its attributes at its end. At one offset, a passage that ends goes before one that
        starts, and of two that end, the one that started later, so that each closes its own."""
        out: dict[Path, list[tuple[int, tuple, str]]] = {}
        for place in self.places:
            out.setdefault(place.path, []).extend((
                (place.start, (1,), "["),
                (place.end, (0, -place.start), f']{{.{SAID} data-said="{place.anchor}"}}'),
            ))  # fmt: skip
        return out


def texts_of(project) -> dict[Path, str]:
    """The manuscript's files as the placing reads them, by their resolved paths: the files the
    view prints (`test_the_files_the_placing_reads_are_the_files_the_view_prints`)."""
    from manuscript_guard.contracts import read_text
    from manuscript_guard.gates.numbers import source_files

    return {path.resolve(): read_text(path) for path in source_files(project.path("manuscript"))}


def placing(project, items, namespace, pandoc: str, rests=(), texts=None) -> Placing:
    """Where the sentences of `items` stand, each passage marked once with every item that asks
    about it and every one of `rests` there, and the items with sentences none of which can be
    marked. `texts`, the files as `texts_of` reads them, where they are read already."""
    texts = texts_of(project) if texts is None else texts
    folder = project.path("manuscript").resolve()
    found = _sentences_index(texts, folder) | _methods_index(project, texts, folder, namespace)
    asked: dict[tuple[Path, int, int], list[str]] = {}
    whys: dict[str, str] = {}
    for item in items:
        identifier, used = str(item.get("id")), {}
        for sentence in item.get("sentences") or ():
            key = (str(sentence.get("text")), sentence.get("line"))
            names = [str(sentence[name]) for name in ("file", "section") if sentence.get(name)]
            spans = next((found[(name, *key)] for name in names if (name, *key) in found), [])
            if item.get("group") == "literature":
                # Its own binding's sentences, where another's read alike (round 1 of #1162).
                spans = [one for one in spans if _holds(one[3], identifier)] or spans
            nth = used.get(key, 0)
            used[key] = nth + 1
            if nth < len(spans):
                span = spans[nth][:3]
                asked.setdefault(span, [])
                if identifier not in asked[span]:
                    asked[span].append(identifier)
        if item.get("sentences") and not any(identifier in ids for ids in asked.values()):
            whys[identifier] = NOT_FOUND
    # A passage an item asks about and what it rests on share one mark (PR 3a of the view).
    resting: dict[tuple[Path, int, int], list[int]] = {}
    for index, rest in enumerate(rests):
        resting.setdefault((rest.path, rest.start, rest.end), []).append(index)
    spans = {span: (tuple(asked.get(span, ())), tuple(resting.get(span, ())))
             for span in [*asked, *(one for one in resting if one not in asked)]}  # fmt: skip
    places = _nested(spans, texts, _prefix(texts.values()))
    kept: list[Place] = []
    why: dict[str, str] = {}
    for path in dict.fromkeys(place.path for place in places):
        held, said = _checked(texts[path], [one for one in places if one.path == path], pandoc)
        kept += held
        why |= said
    marked = {identifier for place in kept for identifier in place.items}
    for place in places:
        for identifier in place.items:
            if identifier not in marked:
                whys.setdefault(identifier, why.get(place.anchor, READ_OTHERWISE))
    order = [str(item.get("id")) for item in items]
    unplaced = tuple((one, whys[one]) for one in order if one in whys and one not in marked)
    return Placing(tuple(kept), unplaced)


def _holds(sentence: str | None, identifier: str) -> bool:
    """Whether `sentence`, as written, holds the binding of the literature item `identifier`:
    the item's words show a binding by its last name only (`produce._without_bindings`), and
    its identifier is the producer's own digest of the whole one."""
    from manuscript_guard.checking.produce import BINDING, _identifier

    return any(found.group("ns") == "lit" and _identifier("lit", found.group("key")) == identifier
               for found in BINDING.finditer(sentence or ""))  # fmt: skip


def _sentences_index(texts: dict[Path, str], folder: Path) -> dict[tuple, list]:
    """Each sentence as `produce` records it: under the file's path from the manuscript folder
    and under its name, at its paragraph's line, in its words with each binding by its name;
    with where it stands, and as it is written."""
    from manuscript_guard.checking.produce import _without_bindings
    from manuscript_guard.text.masking import blank_comments

    found: dict[tuple, list] = {}
    for path, text in texts.items():
        for line, sentence, start, end in sentences(blank_comments(text)):
            for name in _names(path, folder):
                found.setdefault((name, _without_bindings(sentence), line), []).append(
                    (path, start, end, sentence))
    return found


def sentences(body: str) -> list[tuple[int, str, int, int]]:
    """Each sentence of `body` as `produce._sentences_of` cuts it, with where it starts and ends
    in `body`: the cut is made in a paragraph with its spaces made one, and only spaces differ,
    so the n-th letter of the sentence is the n-th of the paragraph that is not a space."""
    from manuscript_guard.checking.produce import _split

    out: list[tuple[int, str, int, int]] = []
    line, at = 1, 0
    for paragraph in body.split("\n\n"):
        flat = " ".join(paragraph.split())
        letters = [index for index, char in enumerate(paragraph) if not char.isspace()]
        before = list(itertools.accumulate((char != " " for char in flat), initial=0))
        seen = 0
        for sentence in _split(flat) if flat else ():
            first = flat.find(sentence, seen)
            if first < 0:
                continue
            seen = first + len(sentence)
            low, high = before[first], before[seen]
            if high > low:
                out.append((line, sentence, at + letters[low], at + letters[high - 1] + 1))
        line += paragraph.count("\n") + 2
        at += len(paragraph) + 2
    return out


def _methods_index(project, texts: dict[Path, str], folder: Path, namespace) -> dict[tuple, list]:
    """Each Methods claim and open paragraph as the methods group records it (`methods.bound`,
    with the values `produce._method_items` shows), where it stands. None where G9 cannot read
    the Methods, which leaves that group out of the page too."""
    from manuscript_guard.checking.methods import bound
    from manuscript_guard.contracts._schema import ContractError
    from manuscript_guard.gates.methods import anchored
    from manuscript_guard.gates.pointers import display_numbers

    try:
        claims, open_ = anchored(project)
        numbers = display_numbers(project).bindings() if claims or open_ else {}
    except ContractError:
        return {}
    shown = numbers | {ref: str(value.display or value.value) for ref, value in namespace.items()}
    found: dict[tuple, list] = {}
    for one in [*claims, *open_]:
        path = Path(one.path).resolve()
        span = _span_of(texts.get(path, ""), one.line, one.text)
        if span is None:
            continue
        for name in _names(path, folder):
            found.setdefault((name, bound(one.text, shown)[0], one.line), []).append(
                (path, *span, None))
    return found


def _span_of(text: str, line: int, words: str) -> tuple[int, int] | None:
    """Where `words`, its spaces each one, first stand in `text` from the start of `line`."""
    from manuscript_guard.text.masking import blank_comments

    if not words or line < 1:
        return None
    body = blank_comments(text) if "<!--" in text else text
    start = 0
    for _ in range(line - 1):
        start = body.find("\n", start) + 1
        if start == 0:
            return None
    found = re.compile(r"\s+".join(map(re.escape, words.split(" ")))).search(body, start)
    return (found.start(), found.end()) if found else None


def _names(path: Path, folder: Path) -> tuple[str, ...]:
    """How an item names a file: by its path under the manuscript folder, or by its name."""
    try:
        under = path.relative_to(folder).as_posix()
    except ValueError:
        return (path.name,)
    return tuple(dict.fromkeys((under, path.name)))


def _prefix(texts) -> str:
    """The start of every anchor: `mgsaid`, lengthened until no file holds it, so that a span
    an author wrote as the view writes one does not carry the name of a passage the view marked.
    One that comes to carry it all the same, written otherwise or outside the files, names the
    passage a second time, and the view marks neither (`reading._named_twice`). That holds
    because the view's own span is in the paper wherever the placing kept it: the placing reads
    the files the view prints, and keeps a mark only where its file reads as it did without it
    (round 2 of #1162). A passage lost all the same would leave the other span the only one."""
    prefix = _PREFIX
    while any(prefix in text for text in texts):
        prefix += "x"
    return prefix


def _nested(asked: dict[tuple[Path, int, int], tuple[tuple[str, ...], tuple[int, ...]]],
            texts: dict[Path, str], prefix: str = _PREFIX) -> list[Place]:  # fmt: skip
    """The passages as places, each held whole by any it starts inside: one that runs on past
    the end of the one holding it, as a cited sentence does past a Methods claim that ends at an
    anchor in it, is marked in two parts, the first held and the rest after, both opening the
    same items. The rest starts at its first letter, since pandoc drops a space a span starts
    with."""
    work = [(str(path), start, -end, path, ids) for (path, start, end), ids in asked.items()]
    heapq.heapify(work)
    places: list[Place] = []
    holding: list[Place] = []
    while work:
        _name, start, negative_end, path, ids = heapq.heappop(work)
        end = -negative_end
        while holding and (holding[-1].path != path or holding[-1].end <= start):
            holding.pop()
        if holding and end > holding[-1].end:
            text, rest = texts[path], holding[-1].end
            while rest < end and text[rest].isspace():
                rest += 1
            if rest < end:
                heapq.heappush(work, (str(path), rest, -end, path, ids))
            end = holding[-1].end
        place = Place(f"{prefix}{len(places) + 1}", path, start, end, *ids)
        places.append(place)
        holding.append(place)
    return places


def _checked(text: str, places: list[Place], pandoc: str) -> tuple[list[Place], dict[str, str]]:
    """The places of one file whose marks leave pandoc's reading of it as it was, and why each
    other is left out: the marks in a block that reads otherwise are taken out, and once more,
    and the file is read again with the rest. Where it still reads otherwise, or nothing in
    what changed names a mark, the marks it names are left out for their paragraph and the
    others as untraced; where pandoc does not read it, or not in time, they are unread (round 2
    of #1162)."""
    plain = _read(text, pandoc)
    if plain is None:
        return [], dict.fromkeys((place.anchor for place in places), UNREAD)
    expected = [_key(block) for block in plain]
    kept, why = list(places), {}
    for attempt in range(_ATTEMPTS + 1):
        read = _read(marked(text, kept), pandoc)
        if read is None:
            return [], why | dict.fromkeys((place.anchor for place in kept), UNREAD)
        keys = [_key(block) for block in read]
        matcher = difflib.SequenceMatcher(None, keys, expected, autojunk=False)
        changed = [read[index] for tag, low, high, _a, _b in matcher.get_opcodes()
                   if tag != "equal" for index in range(low, high)]  # fmt: skip
        if not changed:
            return kept, why
        # An anchor is found however pandoc holds it: as an attribute, or as letters of a code
        # span or a string, where it is escaped (round 1 of #1162).
        read_as = [json.dumps(block) for block in changed]
        blamed = {place.anchor for place in kept
                  if any(re.search(re.escape(place.anchor) + r"(?!\d)", one) for one in read_as)}
        why |= dict.fromkeys(blamed, READ_OTHERWISE)
        kept = [place for place in kept if place.anchor not in blamed]
        if not blamed or attempt == _ATTEMPTS:
            break
    return [], why | dict.fromkeys((place.anchor for place in kept), UNTRACED)


def _read(markdown: str, pandoc: str) -> list | None:
    """Pandoc's blocks of `markdown`, read as `annotate` reads them, in the time the view gives
    pandoc (round 1 of #1162); None where it fails or does not finish."""
    from manuscript_guard.checking.reading import PANDOC_SECONDS

    try:
        finished = subprocess.run([pandoc, "-f", "markdown", "-t", "json"],
                                  input=markdown.encode("utf-8"), capture_output=True,
                                  timeout=PANDOC_SECONDS, check=False)  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return None
    return json.loads(finished.stdout)["blocks"] if finished.returncode == 0 else None


def marked(text: str, places: list[Place]) -> str:
    """`text` with the marks of `places` put in, as `annotate` puts them."""
    inserts = Placing(tuple(places)).inserts().get(places[0].path, []) if places else []
    out, cursor = [], 0
    for offset, _rank, written in sorted(inserts, key=lambda one: (one[0], one[1])):
        out += [text[cursor:offset], written]
        cursor = offset
    return "".join([*out, text[cursor:]])


def _key(block) -> str:
    return json.dumps(_plain(block), sort_keys=True)


def _plain(node):
    """Pandoc's reading with each mark replaced by what it holds, neighbouring words joined."""
    if isinstance(node, list):
        out: list = []
        for item in node:
            if isinstance(item, dict) and item.get("t") == "Span" and SAID in item["c"][0][1]:
                out.extend(_plain(item["c"][1]))
            else:
                out.append(_plain(item))
        joined: list = []
        for item in out:
            if _is_word(item) and joined and _is_word(joined[-1]):
                joined[-1] = {"t": "Str", "c": joined[-1]["c"] + item["c"]}
            else:
                joined.append(item)
        return joined
    if isinstance(node, dict):
        return {key: _plain(value) for key, value in node.items()}
    return node


def _is_word(item) -> bool:
    return isinstance(item, dict) and item.get("t") == "Str"
