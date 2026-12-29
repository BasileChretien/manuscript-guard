"""What an edit leaves to the letter: what is no word, and a name with a figure in it.

Other words for a passage, or a translation of it, leave each number as it is, and `reworded` holds
that. It does not see I21 made J21, nor an address altered. This says which of these an edit
changed, and whether that is certain.

**What is no word**: code, an address, a label, a note's mark. Each stands as often after the edit
as before it.

**A name with a figure in it**: letters and figures with no space between them, the I21 of a
diagnosis, IL-6, 5-FU, 17q21, 6-month. No list says which of them are names, and none which are
words. It is the same with other capitals, however its parts are joined, parted by a space, and as
one or several.

**What is certain is refused**: other letters beside the same figures, or a name whose figure went
or came with it. **What cannot be told is said** above the change, for the person to see: IL-6 made
interleukin-6, SGLT2i made SGLT2 inhibitor, mid-2019 made the middle of 2019, HIV-1-infected made
HIV-1-positive, an address that Japanese goes on after with no space. Nothing else that changed
passes with nothing said, but for a name that a space parts in both texts, which is words (Known
gaps).
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from functools import cached_property
from itertools import islice
from pathlib import Path

from manuscript_guard.findings import FAIL, WARN, Finding, cut
from manuscript_guard.said import say

_ADDRESS = "the address"
#: What is no word, by the name `masked_spans` finds it under. A comment is not among them: it is
#: not printed.
_NO_WORDS = {
    "fenced-code": "the listing", "link-address": _ADDRESS, "autolink": _ADDRESS,
    "url": _ADDRESS, "link-target": _ADDRESS, "footnote": "the note's mark",
    "pandoc-attr": "the label",
}  # fmt: skip
#: The one of them that nothing ends but a space: an address typed as it is.
_BARE = "url"
#: What stands beside an address and is none of it: before it, and after it.
_OPENS, _CLOSES = " ](<\"'\u2018\u201c", " )>.,;:]\"'\u2019\u201d"
#: The marks of Japanese and Chinese, which end an address, as a bracket or a comma does that such a
#: script goes on after; and the letters of those scripts and of others that put no space between
#: words, which may be its own or go on after it.
_MARKS = "\u3000-\u3003\u3008-\u301f\uff00-\uff0f\uff1a-\uff20\uff3b-\uff65"
_UNSPACED = ("\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff"
             "\u3000-\u30ff\u3400-\u9fff\uac00-\ud7a3\uff00-\uffef")  # fmt: skip
_FROM_A_MARK = re.compile(rf"(?:[{_MARKS}]|(?<=[).,;:\]\"'])[{_UNSPACED}]).*", re.DOTALL)
_GOES_ON = re.compile(rf"[{_UNSPACED}].*", re.DOTALL)
_ANOTHER = re.compile(rf"(?<=[{_UNSPACED}])(?=https?://|www\.|doi:|10\.[0-9]{{4,9}}/)")

#: The letters of a name: Latin, Greek and Cyrillic, and the sign of a millionth.
_LETTERS = r"A-Za-z\u00b5\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f\u0370-\u03ff\u0400-\u04ff"
_HYPHENS = r"\u2010\u2011\u2013-"
#: Letters and figures with no space between them, however they are joined: the c.35G>A of a variant
#: too, and not by two hyphens, which are a dash.
_JOINED = re.compile(
    rf"[{_LETTERS}0-9]+(?:(?:(?!--)[~^_{_HYPHENS}]|(?<=[_^])\{{|\\?\*|[.:](?=[0-9])|(?<=[A-Z])>(?=[A-Z])){{1,3}}"
    rf"[{_LETTERS}0-9]+)*")
#: A figure set low by its own sign, the 2 of a CO2, and the wide letters and figures of Japanese.
_PLAIN = {**{0x2080 + figure: 0x30 + figure for figure in range(10)}, **{
    one: one - 0xFEE0 for one in (*range(0xFF10, 0xFF1A), *range(0xFF21, 0xFF3B),
                                  *range(0xFF41, 0xFF5B))}}  # fmt: skip
#: The mark of a note or of a reference set high after a word, cases^1^: no part of a name.
_SET_HIGH = re.compile(r"(?<=[a-z]{3})\^[0-9].*", re.DOTALL)
_PIECES = re.compile(rf"[0-9]+|((?<=[0-9])s(?![{_LETTERS}]))|[{_LETTERS}]+")
#: What may stand between two pieces of one name: a hyphen, a space, a line's end, a mark of a face.
_BETWEEN = re.compile(r"[\W_]{0,3}")
#: Letters joined before a name that is whole without them, and a word joined after one.
_BEFORE_ONE = re.compile(rf"([{_LETTERS}]+)[{_HYPHENS}]([{_LETTERS}].*[0-9].*)", re.DOTALL)
_AFTER_ONE = re.compile(rf"(.*)[{_HYPHENS}]([{_LETTERS}]{{3,}})", re.DOTALL)
#: More pieces than a name has, and more names with the same figures than an edit changes: past
#: them a name is looked for as it is typed, and held to that many, so that the time stays that of
#: one reading.
_LONG, _MANY = 20, 50
#: How many characters of a thing are said.
_SAID = 80


def to_the_letter(path: Path, before: str, after: str, *, translated: bool) -> list[Finding]:
    """Each thing held to the letter that stands more or fewer times than it did, refused where it
    is certain that it is another. In a translation a name is never refused: HIV-1 is VIH-1 in
    French, and its figure is held as every number is."""
    was, now = _Text.of(before), _Text.of(after)
    return ([_said(path, *one) for one in _held(was, now)]
            + [_said(path, *one, sure=sure and not translated)
               for *one, sure in _named(_Names(was.words), _Names(now.words))])  # fmt: skip


def _said(path: Path, called: str, what: str, stood: int, stands: int, sure: bool) -> Finding:
    from manuscript_guard.reworded import _times

    return Finding("REWORDED", "verbatim-lost" if stood > stands else "verbatim-new", say(
        "{called} '{what}' stood {before} before the edit, and stands {now} now",
        called=called, what=cut(what, _SAID), before=_times(stood) if stood else "nowhere",
        now=_times(stands) if stands else "nowhere",
    ), FAIL if sure else WARN, path)  # fmt: skip


# ------------------------------------------------------------------------ what is no word


@dataclass(frozen=True)
class _Text:
    """What is no word in a text, each by what it is called and as it is typed; which addresses
    nothing ends; and the text without them, nor the results and citations that `reworded` holds."""

    held: Counter[tuple[str, str]]
    unended: frozenset[str]
    words: str

    @classmethod
    def of(cls, text: str) -> _Text:
        from manuscript_guard.reworded import NUMBER, facts
        from manuscript_guard.text.masking import _code_spans, blank, blank_comments, masked_spans

        printed = blank_comments(text.replace("\r\n", "\n").replace("\r", "\n"))
        masked = masked_spans(printed)
        bare = [one for span in masked.get(_BARE, ()) for one in _addresses(printed, *span)]
        spans = [(called, start, end) for name, called in _NO_WORDS.items() if name != _BARE
                 for start, end in masked.get(name, ())]  # fmt: skip
        spans += [("the code", start, end) for start, end in _code_spans(printed)]
        held = [(called, _alone(printed[start:end]) if called == _ADDRESS else printed[start:end])
                for called, start, end in spans]  # fmt: skip
        held += [(_ADDRESS, address) for address, _start, _end in bare]
        gone = [(start, end) for _called, start, end in (*spans, *bare)]
        compared = {fact.start for fact in facts(printed) if fact.kind != NUMBER}
        gone += [span for name in ("placeholder", "citation-bare") for span in masked.get(name, ())
                 if not compared.isdisjoint(range(*span))]  # fmt: skip
        return cls(Counter(held), frozenset(one for one, *_place in bare), blank(printed, gone))


def _alone(address: str) -> str:
    return address.lstrip(_OPENS).rstrip(_CLOSES)


def _addresses(text: str, start: int, end: int) -> Iterator[tuple[str, int, int]]:
    """Each address of a run that no space parts, and the part of it that is certainly one: what
    goes on after it in Japanese is read as words too."""
    for run in _ANOTHER.split(text[start:end]):
        yield _alone(_FROM_A_MARK.sub("", run)), start, start + len(_GOES_ON.sub("", run))
        start += len(run)


def _held(was: _Text, now: _Text) -> Iterator[tuple[str, str, int, int, bool]]:
    lost, new = was.held - now.held, now.held - was.held
    for these, text, others, other in ((lost, was, new, now), (new, now, lost, was)):
        ends = [(_certain(one), one in other.unended) for called, one in others
                if called == _ADDRESS]  # fmt: skip
        begun, begun_bare = {one for one, _bare in ends}, {one for one, bare in ends if bare}
        for called, one in these:
            may_be = begun if one in text.unended else begun_bare
            sure = called != _ADDRESS or _certain(one) not in may_be
            yield called, one, was.held[called, one], now.held[called, one], sure


def _certain(address: str) -> str:
    return _GOES_ON.sub("", address)


# ------------------------------------------------------------------------ a name with a figure


class _Names:
    """The names with a figure of a text, and how often each stands in it."""

    def __init__(self, text: str) -> None:
        self.text = text.translate(_PLAIN)
        #: Each by its letters and figures: as it stands first in that, and as it is typed.
        self.first: dict[tuple[str, ...], tuple[str, str]] = {}
        for found in _JOINED.finditer(self.text):
            name = _SET_HIGH.sub("", found[0])
            known = _known_as(name)
            if _has_both(known):
                typed = "".join(islice(text, found.start(), found.start() + len(name)))
                self.first.setdefault(known, (name, typed))
        self._of_length: dict[int, Counter[tuple[str, ...]]] = {}

    @cached_property
    def _pieces(self) -> list[tuple[str, str, bool, bool, bool]]:
        """Each run of letters or of figures: by any capitals, and by its own; whether it touches
        the one before it; and whether the next one may be of the same name, and past a space."""
        found = _each(self.text)
        pieces, ended = [], -1
        for one, after in zip(found, [*islice(found, 1, None), None], strict=True):
            between = after and _BETWEEN.fullmatch(self.text, one.end(), after.start())
            pieces.append((_piece(one[0]), _own(one[0]), one.start() == ended, bool(between),
                           bool(between) and any(mark.isspace() for mark in between[0])))
            ended = one.end()
        return pieces

    def count(self, name: str) -> int:
        """Its parts joined, or apart and on two lines. Apart, the capitals count: the "at 1" of a
        year is no AT1."""
        size = len(_known_as(name))
        if size > _LONG:
            return self.text.count(name)
        if size not in self._of_length:
            self._of_length[size] = Counter(self._runs(size))
        own = (" ", *(_own(one[0]) for one in _each(name)))
        return self._of_length[size][_known_as(name)] + self._of_length[size][own]

    def _runs(self, size: int) -> Iterator[tuple[str, ...]]:
        """Every run of `size` pieces that may be one name and touches no other piece."""
        after = [*(touches for _any, _own, touches, *_rest in self._pieces), False]
        for at, run in enumerate(zip(*(islice(self._pieces, start, None)
                                       for start in range(size)), strict=False)):  # fmt: skip
            *inner, last = run
            if run[0][2] or after[at + size] or not all(one[3] for one in inner):
                continue
            apart = any(one[4] for one in inner)
            yield (" ", *(one[1] for one in run)) if apart else tuple(one[0] for one in run)


def _has_both(known: tuple[str, ...]) -> bool:
    return len({one.isdigit() for one in known}) == 2


def _known_as(name: str) -> tuple[str, ...]:
    """A name by its letters and figures alone, one of several as one."""
    return tuple(_piece(one[0]) for one in _each(name))


def _each(text: str) -> list[re.Match[str]]:
    """Each run of letters or of figures, but the s of I25s, which makes a name more than one."""
    return [one for one in _PIECES.finditer(text) if one[0] != "s" or not one[1]]


def _one(letters: str) -> str:
    """One month for six months."""
    return re.sub(r"(?<=..)s$", "", letters)


def _piece(letters: str) -> str:
    """By any capitals."""
    return _one(letters).casefold()


def _own(letters: str) -> str:
    """By its own capitals, but for the first letter of a sentence."""
    one = _one(letters).replace("\u00b5", "\u03bc")
    return one.casefold() if len(one) > 1 and one.istitle() else one


def _named(was: _Names, now: _Names) -> Iterator[tuple[str, str, int, int, bool]]:
    changed: dict[tuple[str, ...], tuple[str, str, int, int]] = {}
    for known in dict.fromkeys((*was.first, *now.first)):
        name, typed = was.first.get(known) or now.first[known]
        stood, stands = was.count(name), now.count(name)
        if stood != stands:
            changed[known] = name, typed, stood, stands
    others = _others((name, stood, stands) for name, _typed, stood, stands in changed.values())
    figures = [Counter(re.findall("[0-9]+", one.text)) for one in (was, now)]
    for known, (name, typed, stood, stands) in changed.items():
        fewer, more = reversed(figures) if stood > stands else figures
        its_own = [one for one in known if one.isdigit()]
        with_its_figure = any(fewer[one] < more[one] for one in its_own)
        yield "the name", typed, stood, stands, name in others or with_its_figure


def _others(changed: Iterable[tuple[str, int, int]]) -> set[str]:
    """The names certainly put for another: one that came where others with its figures went, and is
    none of those written otherwise; and those."""
    by_figures: dict[tuple[str, ...], tuple[list[str], list[str]]] = {}
    for name, stood, stands in changed:
        gone, come = by_figures.setdefault(tuple(re.findall("[0-9]+", name)), ([], []))
        (gone if stood > stands else come).append(name)
    others: set[str] = set()
    for gone, come in by_figures.values():
        for one in come:
            if gone and all(_is_other(went, one) for went in islice(gone, _MANY)):
                others.update((one, *islice(gone, _MANY)))
    return others


def _is_other(one: str, two: str) -> bool:
    """Whether of two names with the same figures neither can be the other written otherwise: a word
    for letters, as interleukin-6 is IL-6, a word cut short, as 30-min is 30-minute, or letters that
    are words apart in the other, as SGLT2i is an SGLT2 inhibitor."""
    pairs = zip(*map(_beside, _without_what_both_have(_whole(one), _whole(two))), strict=True)
    return any(
        these and those and _piece(these) != _piece(those) and not _may_be_written_out(these, those)
        for these, those in pairs
    )


def _whole(name: str) -> str:
    """Without the words joined after it: the HIV-1 of HIV-1-infected."""
    for _word in range(_LONG):
        found = _AFTER_ONE.fullmatch(name)
        if not found or not _is_small(found[2]) or not _has_both(_known_as(found[1])):
            break
        name = found[1]
    return name


def _without_what_both_have(one: str, two: str) -> tuple[str, str]:
    """The PD-1 and the PD-L1 of anti-PD-1 and anti-PD-L1."""
    for _word in range(_LONG):
        first, second = _BEFORE_ONE.fullmatch(one), _BEFORE_ONE.fullmatch(two)
        if not first or not second or _piece(first[1]) != _piece(second[1]):
            break
        one, two = first[2], second[2]
    return one, two


def _beside(name: str) -> list[str]:
    """Its letters, before, between and after its figures."""
    return [re.sub(rf"[^{_LETTERS}]", "", one) for one in re.split("[0-9]+", name)]


def _may_be_written_out(one: str, two: str) -> bool:
    """A word for letters, interleukin for IL and hour for hr, or a word for how it begins, min for
    minute. Three small letters are a word beside capitals alone: mcg is none for mg."""
    one, two = _one(one), _one(two)
    a_word = _is_word(one) != _is_word(two)
    if not _is_small(one) or not _is_small(two):
        return a_word
    short, long = sorted((_piece(one), _piece(two)), key=len)
    return long.startswith(short) or (a_word and len(long) > 3)


def _is_word(letters: str) -> bool:
    return "aaa" in "".join("a" if one.islower() else "A" for one in letters)


def _is_small(letters: str) -> bool:
    return letters.islower() or _is_word(letters)
