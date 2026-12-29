"""What an edit leaves to the letter: what is no word, and a name with a figure in it.

Other words for a passage, or a translation of it, leave each number as it is, and `reworded` holds
that. It does not see I21 made J21, nor an address altered. This says which of these an edit
changed.

**What is no word**: code, an address, a label, a note's mark. Each stands as often after the edit
as before it, or the edit is refused.

**A name with a figure in it**: letters and figures with no space between them, the I21 of a
diagnosis, IL-6, 5-FU, 17q21, 10mM, 6-month. No list says which of them are names, and none which
are words. It is read whole: what is set high or low in it, and what stands after a stroke or in a
bracket. It is the same however its parts are joined, parted by a space, and as one or several.

**What changed is said above the change, and is refused only where it is certain** (`_certain`): the
same figures with another letter beside them, or with other capitals, as many; the same letters
with other figures; another unit of time or of mass. All else is for the person to see: IL-6 made
interleukin-6, 2-sided made 2-tailed, 10mM made 10mm. Rejected: to tell a name written otherwise
from another name. Three such rules were tried, and each refused ordinary edits and let names pass
with nothing said.

A name that a space parts in both texts is words, and only the person sees it (Known gaps).
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from functools import cached_property
from itertools import pairwise
from pathlib import Path

from manuscript_guard.findings import FAIL, WARN, Finding, cut
from manuscript_guard.said import say

_ADDRESS, _CODE, _NAME = say("the address"), say("the code"), say("the name")
_NOWHERE = say("nowhere")
#: What is no word, by the name `masked_spans` finds it under. A comment is not among them: it is
#: not printed.
_NO_WORDS = {
    "fenced-code": say("the listing"), "link-address": _ADDRESS, "autolink": _ADDRESS,
    "url": _ADDRESS, "link-target": _ADDRESS, "footnote": say("the note's mark"),
    "pandoc-attr": say("the label"),
}  # fmt: skip
#: The one of them that nothing ends but a space: an address typed as it is. And the one that is
#: read to its first bracket, which a file's own name may hold.
_BARE, _TARGET = "url", "link-target"
#: What stands beside an address and is none of it: before it, and after it.
_OPENS, _CLOSES = " ](<\"'\u2018\u201c", " )>.,;:]\"'\u2019\u201d"
#: The letters and marks of Japanese and Chinese, and of others that put no space between words:
#: they may be an address's own, or go on after it.
_UNSPACED = ("\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff"
             "\u3000-\u30ff\u3400-\u9fff\uac00-\ud7a3\uff00-\uffef")  # fmt: skip
_WIDE = re.compile(f"[{_UNSPACED}]")
_GOES_ON = re.compile(rf"[{_UNSPACED}].*", re.DOTALL)
_ANOTHER = re.compile(rf"(?<=[{_UNSPACED}])(?=https?://|www\.|doi:|10\.[0-9]{{4,9}}/)")
#: Those of the marks that end an address, and the brackets, which do where it has opened none.
_STOPS = "\u3000\u3001\u3002\uff01\uff0c\uff0e\uff1b\uff1f\uff61\uff64"
_BRACKETS = dict(zip(")]\uff09\uff3d\uff5d\u3009\u300b\u300d\u300f\u3011\u3015\uff63",
                     "([\uff08\uff3b\uff5b\u3008\u300a\u300c\u300e\u3010\u3014\uff62", strict=True))
#: How far the end of a link's target is looked for, past its first bracket.
_TO_ITS_END = 300

#: The letters of a name: Latin, Greek and Cyrillic. Its figures, those set low and high by their
#: own signs too, as its letters may be. And the letters of Japanese that a measure is written in,
#: 5\u30b0\u30e9\u30e0.
_LETTERS = r"A-Za-z\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f\u0370-\u03ff\u0400-\u04ff"
_SMALLER = r"\u02b0-\u02b8\u1d2c-\u1d6a\u2071\u207f\u2090-\u209c"
_LOW, _HIGH = "\u2080-\u2089", "\u2070\u00b9\u00b2\u00b3\u2074-\u2079"
_FIGURES = f"0-9{_LOW}{_HIGH}"
#: The units that are one sign: a degree of either scale, the ohm, the mg of \u338e.
_UNIT_SIGNS = r"\u2103\u2109\u2126\u3380-\u33df"
_EITHER = f"{_LETTERS}{_SMALLER}{_FIGURES}{_UNIT_SIGNS}"
_MEASURE = r"\u30a1-\u30fa\u30fc"
_HYPHENS = r"\u2010\u2011\u2013\-"
#: One character for another that is written for it: the wide letters and figures of Japanese, the
#: sign of a millionth, a minus.
_PLAIN = {**{one: one - 0xFEE0 for one in (*range(0xFF10, 0xFF1A), *range(0xFF21, 0xFF3B),
                                           *range(0xFF41, 0xFF5B))},
          0xB5: 0x3BC, 0x2212: 0x2D}  # fmt: skip
#: A sign after a name, or before the figure of a power: the + of HER2+ and of HER2(+), both of an
#: Nrf2+/-, the - of a 10^-6.
_SIGN = (rf"(?<=[{_EITHER}])\+(?![{_FIGURES}])|(?<=[{_FIGURES}])-(?!\n?[{_EITHER}]|-)"
         r"|(?<=\^)[+-]|(?<=\^\{)[+-]|(?<=[+-]/)[+-]|(?<=\()[+-](?=\)|\Z)"
         r"|[\u207a\u207b]")  # fmt: skip
#: Of a sign or a unit at the level of the text: its minus, and not the degree of a \u2103, which is
#: none of its letters where it is typed apart.
_LEVEL = {0x2212: "-", 0xB0: None}
#: What sets the face or the level of what follows it, in LaTeX and in HTML.
_SET = r"\\[A-Za-z]+\{|</?su[bp]>"
#: Letters and figures with no space between them, however they are joined: by a hyphen, a stroke, a
#: bracket, what sets one high or low or in a face, the point of a c.35G>A, the colons of two genes
#: that are one. Not by two hyphens, a dash. A measure in Japanese begins where its run of figures
#: does, so that a long run is read once and not from each of its figures.
_TO = rf"[.,{_HYPHENS}\u301c\uff5e]"
_JOINED = re.compile(
    rf"(?<![0-9])(?<![0-9]{_TO})[0-9]+(?:{_TO}[0-9]+)*[{_MEASURE}]+|[{_MEASURE}]+"
    rf"|[{_EITHER}]+(?:(?:(?!--)[~^_{_HYPHENS}\u207a\u207b]|(?<=[_^])\{{|{_SET}|\\(?=[A-Za-z_])"
    rf"|[}}$+/%()\u00b7\u22c5\u00d7\u00b0\u2032]|['\u2019](?=[{_HYPHENS}])|\\?\*|[.:;](?=[0-9])"
    rf"|\](?=[{_HYPHENS}]?[A-Za-z0-9])|::(?=[A-Za-z])|(?<=[A-Z])>(?=[A-Z])){{1,4}}[{_EITHER}]+)*"
    rf"(?:[$}}~^]{{0,3}}[{{(]?(?:{_SIGN})(?:/(?:{_SIGN}))?)?")
_PIECES = re.compile(
    rf"(?P<set>{_SET})|[0-9]+|[{_LOW}]+|[{_HIGH}]+|[{_LETTERS}]+|[{_SMALLER}]+|[{_MEASURE}]+"
    rf"|[{_UNIT_SIGNS}]|{_SIGN}")
#: What may stand between two pieces of one name that are not joined.
_BETWEEN = re.compile(r"[\W_]{0,3}")
#: The mark of a note or of a reference, set high after a word or a stop: cases^1,2^, no part of a
#: name. After a Greek letter by its name it is a power.
_SMALL = r"a-z\u00df-\u00f6\u00f8-\u00ff"
_NOTE = re.compile(
    rf"(?:(?<![{_SMALL}])([{_SMALL}]{{3,}})|(?<=[.,;:)\]\"'\u2019\u201d]))"
    rf"(\^[0-9][0-9,;\u2013-]*\^|[{_HIGH}]+)")
_GREEK = frozenset([
    "alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta", "iota", "kappa",
    "lambda", "omicron", "rho", "sigma", "tau", "upsilon", "phi", "chi", "psi", "omega",
])  # fmt: skip
#: More pieces than a name has: past them only the whole of it is looked for, and it is never
#: refused. And how many names with the same figures each is compared with. So the time stays that
#: of a reading.
_LONG, _MANY = 12, 20
#: How many characters of a thing are said.
_SAID = 80


def to_the_letter(path: Path, before: str, after: str, *, translated: bool) -> list[Finding]:
    """Each thing held to the letter that an edit changed, refused where it is certain that it is
    another. In a translation a name is never refused: HIV-1 is VIH-1 in French, and its figure is
    held as every number is."""
    was, now = _Text.of(before), _Text.of(after)
    both = _Names(was.words), _Names(now.words)
    named = [_Named(name, *stands) for name, *stands in _places(*both)]
    changed = [one for one in named if len(one.stood) != len(one.stands)]
    certain = set() if translated else _certain(changed)
    return ([_said(path, *one) for one in _held(was, now)]
            + [_said(path, _NAME, one.name.typed, len(one.stood), len(one.stands),
                     one.name.joined in certain) for one in changed]
            + [_moved(path, *one) for one in _places_changed(named)])  # fmt: skip


def _said(path: Path, called: str, what: str, stood: int, stands: int, sure: bool) -> Finding:
    from manuscript_guard.reworded import _times

    return Finding("REWORDED", "verbatim-lost" if stood > stands else "verbatim-new", say(
        "{called} '{what}' stood {before} before the edit, and stands {now} now",
        called=called, what=cut(what, _SAID), before=_times(stood) if stood else _NOWHERE,
        now=_times(stands) if stands else _NOWHERE,
    ), FAIL if sure else WARN, path)  # fmt: skip


def _moved(path: Path, what: str, other: str) -> Finding:
    return Finding("REWORDED", "verbatim-moved", say(
        "the name '{what}' stood where '{other}' stands now",
        what=cut(what, _SAID), other=cut(other, _SAID),
    ), WARN, path)  # fmt: skip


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
        spans = [(called, start, _to_its_end(printed, start, end) if name == _TARGET else end)
                 for name, called in _NO_WORDS.items() if name != _BARE
                 for start, end in masked.get(name, ())]  # fmt: skip
        spans += [(_CODE, start, end) for start, end in _code_spans(printed)]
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


def _to_its_end(text: str, start: int, end: int) -> int:
    """The end of a link's target whose own name holds brackets, as forest(1).png does."""
    inside = 0
    for found in re.compile(r"\\.|[()\n]").finditer(text, start, end + _TO_ITS_END):
        if found[0] == "\n":
            break
        inside += (found[0] == "(") - (found[0] == ")")
        if found[0] == ")" and not inside:
            return max(end, found.end())
    return end


def _addresses(text: str, start: int, end: int) -> Iterator[tuple[str, int, int]]:
    """Each address of a run that no space parts, and the part of it that is certainly one: what
    goes on after it in Japanese is read as words too."""
    for run in _ANOTHER.split(text[start:end]):
        yield _alone(run[: _ends(run)]), start, start + len(_GOES_ON.sub("", run))
        start += len(run)


def _ends(run: str) -> int:
    """Where an address ends for certain, in a script that goes on after it with no space."""
    opened: Counter[str] = Counter()
    for at, mark in enumerate(run):
        goes_on = mark > "\u3000" or bool(_WIDE.match(run, at + 1))
        if mark in _STOPS or (mark in "\"'" and goes_on):
            return at
        if mark in _BRACKETS:
            if goes_on and not opened[_BRACKETS[mark]]:
                return at
            opened[_BRACKETS[mark]] -= 1
        opened[mark] += 1
    return len(run)


def _held(was: _Text, now: _Text) -> Iterator[tuple[str, str, int, int, bool]]:
    lost, new = was.held - now.held, now.held - was.held
    for these, text, others, other in ((lost, was, new, now), (new, now, lost, was)):
        ends = [(_surely(one), one in other.unended) for called, one in others
                if called == _ADDRESS]  # fmt: skip
        begun, begun_bare = {one for one, _bare in ends}, {one for one, bare in ends if bare}
        for called, one in these:
            may_be = begun if one in text.unended else begun_bare
            sure = called != _ADDRESS or _surely(one) not in may_be
            yield called, one, was.held[called, one], now.held[called, one], sure


def _surely(address: str) -> str:
    """The part of it that is certainly its own."""
    return _alone(_GOES_ON.sub("", address))


# ------------------------------------------------------------------------ a name with a figure


@dataclass(frozen=True)
class _Name:
    """A name with a figure in it, as it is typed, and its letters, figures and signs."""

    typed: str
    pieces: tuple[str, ...]

    @cached_property
    def joined(self) -> tuple[str, ...]:
        return _known(self.pieces, apart=False)

    @cached_property
    def apart(self) -> tuple[str, ...]:
        return _known(self.pieces, apart=True)

    @cached_property
    def figures(self) -> tuple[str, ...]:
        return tuple(one for one in self.pieces if one.isdigit())


def _known(pieces: tuple[str, ...], *, apart: bool) -> tuple[str, ...]:
    """What a name is known by: with its capitals, since a 10mM is no 10mm, but for one that begins
    with a word, Bcl-2 and BCL2. Apart, that has its capitals too, but for the first letter of a
    sentence: the "at 1" of a year is no AT1."""
    if apart:
        first = pieces[0].lower() if len(pieces[0]) > 1 and pieces[0].istitle() else pieces[0]
        return (" ", first, *pieces[1:])
    begins_with_a_word = pieces[0].isalpha() and len(pieces[0]) > 2
    return tuple(one.casefold() for one in pieces) if begins_with_a_word else pieces


class _Names:
    """The names with a figure of a text, and where each stands in it."""

    def __init__(self, text: str) -> None:
        text = _NOTE.sub(_unmarked, text)
        self._plain = text.translate(_PLAIN)
        #: Each as it stands first with nothing parting it.
        self.first: dict[tuple[str, ...], _Name] = {}
        self._long: dict[tuple[str, ...], list[int]] = defaultdict(list)
        #: Each run of letters or of figures: itself, where it stands, and whether it is of the same
        #: name as the one before it, and touches it.
        self._runs: list[tuple[str, int, int, bool, bool]] = []
        for joined in _JOINED.finditer(self._plain):
            pieces, ended = _pieces(joined[0]), -1
            for one, start, end in pieces:
                self._runs.append((one, joined.start() + start, joined.start() + end,
                                   ended >= 0, start == ended))  # fmt: skip
                ended = end
            if len({one.isdigit() for one, *_place in pieces if one[0] not in "+-"}) == 2:
                name = _Name(text[slice(*joined.span())], tuple(one for one, *_place in pieces))
                self.first.setdefault(name.joined, name)
                if len(pieces) > _LONG:
                    self._long[name.joined].append(joined.start())

    def places(self, names: Iterable[_Name]) -> dict[tuple[str, ...], list[int]]:
        """Where each of them stands, by what it is known by joined and apart: apart may be on two
        lines. One that touches another piece is a part of that name, and none of its own."""
        places = defaultdict(list, self._long)
        sizes: dict[str, set[int]] = defaultdict(set)
        for name in names:
            if len(name.pieces) <= _LONG:
                sizes[name.pieces[0].casefold()].add(len(name.pieces))
        for at, (one, start, _end, _of_the_same, touches) in enumerate(self._runs):
            for size in () if touches else sizes.get(one.casefold(), ()):
                apart = self._apart(at, size)
                if apart is not None:
                    run = tuple(piece[0] for piece in self._runs[at : at + size])
                    places[_known(run, apart=apart)].append(start)
        return places

    def _apart(self, at: int, size: int) -> bool | None:
        """Whether a space parts the `size` pieces from `at` on; None where they are no name."""
        run = self._runs[at : at + size + 1]
        if len(run) < size or (len(run) > size and run[size][4]):
            return None
        spaces = False
        for before, after in pairwise(run[:size]):
            between = _BETWEEN.fullmatch(self._plain, before[2], after[1])
            if not after[3] and not between:
                return None
            spaces = spaces or (not after[3] and any(mark.isspace() for mark in between[0]))
        return spaces


def _unmarked(note: re.Match[str]) -> str:
    return note[0] if note[1] in _GREEK else (note[1] or "") + " " * len(note[2])


def _pieces(name: str) -> list[tuple[str, int, int]]:
    """Its letters, figures and signs, and where each stands in it. The s of I25s makes it more than
    one, and that of 30s is a second."""
    if name.isascii() and name.isalpha():
        return [(_one(name), 0, len(name))]
    found: list[tuple[str, int, int]] = []
    letters = False
    for piece in _PIECES.finditer(name):
        if piece["set"]:
            continue
        if piece[0] == "s" and letters and found[-1][0].isdigit() and found[-1][2] == piece.start():
            continue
        letters = letters or piece[0].isalpha()
        level = unicodedata.normalize("NFKC", piece[0]).translate(_LEVEL)
        found.append((_one(level), *piece.span()))
    return found


def _one(letters: str) -> str:
    """One month for six months."""
    return letters[:-1] if len(letters) > 2 and letters[-1] == "s" else letters


# ---------------------------------------------------------------------------- what changed


@dataclass(frozen=True)
class _Named:
    """A name, and where it stood and stands."""

    name: _Name
    stood: list[int]
    stands: list[int]


def _places(was: _Names, now: _Names) -> Iterator[tuple[_Name, list[int], list[int]]]:
    names = {**now.first, **was.first}
    stood, stand = was.places(names.values()), now.places(names.values())
    for known in dict.fromkeys((*was.first, *now.first)):
        name = names[known]
        yield name, *(one.get(known, []) + one.get(name.apart, []) for one in (stood, stand))


def _places_changed(named: list[_Named]) -> Iterator[tuple[str, str]]:
    """Two names with the same figures of which one stands where the other stood: `reworded` says
    which figures stand in another order, and these do not."""
    by_figures: dict[tuple[str, ...], list[_Named]] = defaultdict(list)
    for one in named:
        if len(one.stood) == len(one.stands):
            by_figures[one.name.figures].append(one)
    for alike in by_figures.values():
        if len(alike) > 1:
            stood, stand = (
                sorted((place, len(one.name.pieces), at) for at, one in enumerate(alike)
                       for place in (one.stood if then else one.stands))
                for then in (True, False)
            )  # fmt: skip
            for (*_place, one), (*_place, other) in zip(stood, stand, strict=True):
                if one != other:
                    yield alike[one].name.typed, alike[other].name.typed
                    break


def _certain(changed: list[_Named]) -> set[tuple[str, ...]]:
    """Those certainly put for another: one that came where another went that is like it but for one
    of its letters or its figures, and where none went that it may be written for; and those."""
    gone, come = ([one.name for one in changed
                   if (len(one.stood) > len(one.stands)) is went and len(one.name.pieces) <= _LONG]
                  for went in (True, False))  # fmt: skip
    return {
        name.joined for these, others in ((gone, come), (come, gone))
        for name in _with_other_figures(these, others) + _with_other_letters(these, others)
    }  # fmt: skip


def _with_other_figures(these: list[_Name], others: list[_Name]) -> list[_Name]:
    figures: dict[tuple[str, ...], set[tuple[str, ...]]] = defaultdict(set)
    for name in others:
        figures[_but_its_figures(name)].add(name.figures)
    alike = [(name, figures.get(_but_its_figures(name))) for name in these]
    return [name for name, seen in alike if seen and name.figures not in seen]


def _but_its_figures(name: _Name) -> tuple[str, ...]:
    return tuple("0" if one.isdigit() else _plainly(one) for one in name.pieces)


def _with_other_letters(these: list[_Name], others: list[_Name]) -> list[_Name]:
    but_one: dict[tuple[str, ...], list[str]] = defaultdict(list)
    for name in others:
        for alike, letters in _but_one_of_its_letters(name):
            but_one[alike].append(letters)
    return [
        name for name in these
        if any(_is_other(letters, seen) for alike, letters in _but_one_of_its_letters(name)
               if (seen := but_one.get(alike)))
    ]  # fmt: skip


def _but_one_of_its_letters(name: _Name) -> Iterator[tuple[tuple[str, ...], str]]:
    plain = [_plainly(one) for one in name.pieces]
    for at, one in enumerate(name.pieces):
        if one.isalpha():
            yield (*plain[:at], "", *plain[at + 1 :]), one


def _is_other(letters: str, seen: list[str]) -> bool:
    """Whether it is certainly another than one of these, and none of them written otherwise."""
    seen = seen[:_MANY]
    return any(_differs(letters, one) for one in seen) and not any(
        _plainly(letters) == _plainly(one) or _same_unit(letters, one) for one in seen
    )


def _differs(one: str, two: str) -> bool:
    """Two units; or other capitals, as many; or one letter other, of two at most, or a capital in a
    word: more may be a slip put right, interleucin-6 made interleukin-6."""
    if _unit(one) and _unit(two):
        return True
    if len(one) != len(two):
        return False
    other = [a + b for a, b in zip(one, two, strict=True) if a != b]
    return (one.isupper() and two.isupper()) or (
        len(other) == 1 and (len(one) < 3 or other[0].isupper()))  # fmt: skip


#: The letters typed for a Greek one, the German one for a beta and the n of an \u03c9-3 too, and
#: the ends of a rank, 2nd, which its figure decides.
_TYPED_FOR = str.maketrans("\u03b1\u03b2\u00df\u03b3\u03b4\u03b5\u03ba\u03bb\u03bc\u03c7\u03c9",
                           "abbgdekluxn")  # fmt: skip
_RANKS = {"st": "th", "nd": "th", "rd": "th"}
#: The units of time and of mass, each by the ways it is written.
_UNITS = {written: unit for unit in (
    "s sec second", "min minute", "h hr hour", "d day", "w wk week", "mo month", "y yr year",
    "kg", "g", "mg", "ug mcg", "ng", "pg",
) for written in unit.split()}  # fmt: skip


def _plainly(letters: str) -> str:
    plain = letters.lower().translate(_TYPED_FOR)
    return _RANKS.get(plain, plain)


def _unit(letters: str) -> str | None:
    return _UNITS.get(_plainly(letters))


def _same_unit(one: str, two: str) -> bool:
    return _unit(one) is not None and _unit(one) == _unit(two)
