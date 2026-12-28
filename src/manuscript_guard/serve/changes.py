"""A change to one passage of the paper's text that is in no file yet: what it would make of the
text, and whether that may be.

The app's assistant proposes changes, and a person takes one whole, in part, or in their own words
(`proposals.py`). `made` is asked each time, of the text as it would then be: taking one sentence of
three can lose a number that the three together kept.

**Where it goes.** In a file that `proposed.asked` allows, and where its passage stands there once,
to the letter. A passage that is there twice says nothing of which is meant.

**What it may do to the numbers.** Other words for a passage, or a translation of it, leave each
number and citation as it is (`reworded`), and to the letter what is no word: code, an address, a
label, a note's mark, and a name with a figure in it, the I21 of a diagnosis; in a translation such
a name is named above the change, since HIV-1 is VIH-1 in French. A new sentence may use a result
and a work there is, and may leave one out: each of those is named above the change. It may use none
that is nowhere: not a result, a table or a citation that the paper has not, and not a number typed
by hand that G2 would hold it to. G2 lets some through, the 95 of an interval or the 19 of COVID-19,
and these are named too, since nothing but the person's eye stands between a dose the model made up
and the paper. So is an address, which may be that of a work or of the paper's own data. No change
writes a binding that is none.

**What nobody would see** is refused, whatever it is for: the person is shown the words, and their
yes is to what they see. So is a word to a model that reads the paper later (`hidden.words`).

**In parts.** `parts` cuts a change where a person can take one difference and leave the next, and
`taken` says of the words they took whether that is what they did.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
from pathlib import Path
from typing import TypeVar

from pygls.exceptions import JsonRpcInvalidParams

from manuscript_guard import guard
from manuscript_guard.ai_use_record import CHANGED, IN_PART, PURPOSES, WHOLE
from manuscript_guard.findings import FAIL, WARN, Finding, Report, cut
from manuscript_guard.guard import ALLOWED, REFUSED, Answer
from manuscript_guard.said import say
from manuscript_guard.serve import proposed

DRAFTING, EDITING, TRANSLATION = PURPOSES
#: The characters a passage has at most, and what comes in its place: some ten printed pages.
MOST = 20_000

#: Why a change was not made, for a front end to say it in its own words.
MALFORMED = "malformed"
NO_PLACE, NOT_ONCE, NO_CHANGE = "no-place", "not-once", "no-change"
FACTS, MADE_UP, A_KEY, UNSEEN = "facts", "made-up", "key", "unseen"
NOT_READ, CANNOT_TELL = "not-read", "cannot-tell"

#: Of the characters that print nothing, those a language or an emoji has a use for: the joiners,
#: the marks of direction, the two that say how a sign is drawn, and the soft hyphen. A joiner
#: inside a word of a script that has none is found all the same (`zero_width_in`).
_OF_USE = frozenset("\u200c\u200d\u200e\u200f\u061c\ufe0e\ufe0f\u00ad")

_T = TypeVar("_T")


class NotMade(Exception):
    """The change may not be made. It says why, for a model and for a person: with no whole path,
    and no words of a file that were not in the change. `report` holds what the comparison found,
    where that is why."""

    def __init__(self, code: str, why: str, report: Report | None = None) -> None:
        super().__init__(why)
        self.code = code
        self.report = report


@dataclass(frozen=True)
class Edit:
    """What is to be changed: the words `passage` of a file of the text, into `words`."""

    file: str
    passage: str
    words: str
    #: One of `PURPOSES`: what it is for says what it may do.
    purpose: str


@dataclass(frozen=True)
class Made:
    """The text with the change in it."""

    text: str
    #: The heading it stands under, and None before the first.
    section: str | None
    #: What the person is told of it, all of it warnings.
    report: Report


def told(folder: Path, work: Callable[[], _T]) -> _T:
    """What `work` gives of the paper `folder` is in, or `NotMade` that says why it could not."""
    done: list[_T] = []
    refused: list[NotMade] = []

    def ask() -> Answer:
        try:
            done.append(work())
        except NotMade as no:
            refused.append(no)
            return Answer(REFUSED, str(no))
        except JsonRpcInvalidParams as error:
            # What stopped the reading of a text, a file or the system, is worded by `or_no`.
            if isinstance(error.__context__, Exception):
                raise error.__context__ from None
            refused.append(NotMade(NO_PLACE, error.message))
            return Answer(REFUSED, f"{error.message}. {proposed.ONLY}")
        return Answer(ALLOWED)

    answer = guard.or_no(ask, folder)
    if answer.allowed:
        return done[0]
    code, report = (refused[0].code, refused[0].report) if refused else (CANNOT_TELL, None)
    raise NotMade(code, answer.why, report)


def made(folder: Path, path: Path, edit: Edit, text: str) -> Made:
    """`text`, what the file at `path` of the paper in `folder` says or is about to, with `edit`
    made in it. `NotMade` where it may not be."""
    return told(folder, lambda: _made(folder, path, edit, text))


def _made(folder: Path, path: Path, edit: Edit, text: str) -> Made:
    at = text.find(edit.passage)
    once = at >= 0 and text.find(edit.passage, at + 1) < 0
    after = text[:at] + edit.words + text[at + len(edit.passage) :] if once else text
    # Asked first, so that nothing is said of a file that is none of the text.
    answer = proposed.asked(folder, edit.file, after)
    if not answer.allowed:
        raise NotMade(NO_PLACE, answer.why)
    _worth_making(edit)
    if not once:
        times = "is there more than once: quote more of what stands around it" if at >= 0 else \
            "is not there: quote it to the letter, as the file has it now"  # fmt: skip
        raise NotMade(NOT_ONCE, f"the passage has to stand in {edit.file} once, and it {times}")
    unseen = list(_not_seen(after) - _not_seen(text))
    if unseen:
        raise NotMade(UNSEEN, "it holds what the person shown it would not see, or what is said to "
                      f"a model: {'; '.join(unseen)}")  # fmt: skip
    return Made(after, _section(after, at), _compared(folder, path, edit, text, after))


def _worth_making(edit: Edit) -> None:
    from manuscript_guard.sent.keys import withheld

    if not edit.passage.strip():
        raise NotMade(NO_CHANGE, "it names no passage to change")
    if edit.words == edit.passage:
        raise NotMade(NO_CHANGE, "it changes nothing: the words are those that are there")
    if max(len(edit.passage), len(edit.words)) > MOST:
        raise NotMade(NO_CHANGE, f"it is longer than {MOST:,} characters: change one passage at "
                      "a time")  # fmt: skip
    if withheld(edit.words) != edit.words:
        raise NotMade(A_KEY, "it holds what reads as a key or a password")


def _not_seen(text: str) -> Counter[str]:
    """What a text holds that is not seen where it is shown, and what it says to a model."""
    from manuscript_guard.hidden.words import prints_nothing, to_a_model_in, zero_width_in

    found = Counter(one.why for one in zero_width_in(text))
    found.update(f"words to a model, {one.said!r}" for one in to_a_model_in(text))
    for one in set(text) - _OF_USE:
        if prints_nothing(one):
            found[f"U+{ord(one):04X}, which prints nothing"] = text.count(one)
    return found


def _section(text: str, at: int) -> str | None:
    from manuscript_guard.text.blocks import find_headings

    above = [one.title for one in find_headings(text) if one.start <= at]
    return above[-1] if above else None


# ------------------------------------------------------------------------ what it does


def _compared(folder: Path, path: Path, edit: Edit, before: str, after: str) -> Report:
    """What the person is told of the change, or `NotMade`."""
    from manuscript_guard.reworded import NotRead, of_a_text

    try:
        report = of_a_text(path, before, after)
    except NotRead as error:
        raise NotMade(NOT_READ, str(error)) from None
    loose = _no_bindings(after) - _no_bindings(before)
    if loose:
        raise NotMade(MADE_UP, "; ".join(f"{raw} is no binding" for raw in loose))
    report = report.with_findings(
        *_to_the_letter(path, before, after, translated=edit.purpose == TRANSLATION))  # fmt: skip
    if edit.purpose == DRAFTING:
        new = _from_nowhere(folder, path, before, after)
        if new:
            raise NotMade(MADE_UP, "a new sentence uses only what the paper has: "
                          f"{'; '.join(new)}")  # fmt: skip
        return replace(report, findings=tuple(
            replace(one, severity=WARN) if one.severity == FAIL else one
            for one in report.findings))  # fmt: skip
    if report.failures:
        said = "; ".join(dict.fromkeys(one.message for one in report.failures))
        raise NotMade(FACTS, "other words for a passage, or a translation, leave each number, code "
                      f"and citation as it is: {said}", report)  # fmt: skip
    return report


def _no_bindings(text: str) -> Counter[str]:
    from manuscript_guard.text.placeholders import parse

    return Counter(raw for raw, *_place in parse(text)[1])


#: What is no word and is held to the letter, by the name `masked_spans` finds it under. A comment
#: is not among them: it is not printed.
_NO_WORDS = {
    "fenced-code": "the listing", "link-address": "the address", "autolink": "the address",
    "url": "the address", "link-target": "the address", "footnote": "the note's mark",
    "pandoc-attr": "the label",
}  # fmt: skip
_LETTERS = r"A-Za-z\u0370-\u03ff"
#: What joins the parts of a name, and what may stand there in its place.
_JOINS, _OR_A_SPACE = r"[-~^\u2010\u2011]|\\?\*", r"[-~^ \u2010\u2011]|\\?\*"
_REST = rf"[0-9][{_LETTERS}0-9~^]*(?:[.:][0-9][{_LETTERS}0-9]*)*"
#: A word of the language joined to a number, mid-2019 or the type-2 of a diabetes. A short one with
#: a capital is a name, Bcl-2, but for these.
_WORD = r"(?:[a-z]{3,}|[A-Z][a-z]{3,}|Age|Day|Mid|Pre|Top)[-\u2010\u2011][0-9]"
#: A name with a figure in it: I21, S72.001A, CYP2D6, COVID-19, CO~2~, HLA-B*57:01; and one that
#: begins with its figure, 5-FU. In Japanese it may stand against the letter before it. A word
#: joined to a number is none: an edit parts them, and the number is held as every number is.
_NAMED = (
    re.compile(rf"(?<![{_LETTERS}])(?!{_WORD})"
               rf"[{_LETTERS}]+(?:{_JOINS})?{_REST}"),
    re.compile(r"(?<![A-Za-z0-9.,\u2010\u2011-])[0-9]+[-\u2010\u2011]?[A-Z]{2,}[A-Za-z0-9]*"),
)  # fmt: skip
#: The same however it is written, COVID 19 or Figure 1: what such a name is counted by.
_WRITTEN = (
    re.compile(rf"(?<![{_LETTERS}])[{_LETTERS}]+(?:{_OR_A_SPACE})?{_REST}"),
    re.compile(r"(?<![A-Za-z0-9.,\u2010\u2011-])[0-9]+[- \u2010\u2011]?[A-Z]{2,}[A-Za-z0-9]*"),
)
#: What stands beside an address and is none of it: before it, and after it.
_OPENS, _CLOSES = " ](<\"'\u2018\u201c", " )>.,;:]\"'\u2019\u201d"
#: Where Japanese or Chinese goes on after an address, with no space.
_GOES_ON = re.compile(r"[\u3000-\u30ff\u3400-\u9fff\uff00-\uffef].*", re.DOTALL)
#: How many characters of a thing are said.
_SAID = 80


def _no_words(text: str) -> tuple[list[tuple[str, str]], str]:
    """The code, the addresses, the labels and the notes' marks of a text, each by what it is
    called and as it is typed; and what is left of the text without them."""
    from manuscript_guard.text.masking import _code_spans, blank, blank_comments, masked_spans

    printed = blank_comments(text)
    spans = [(called, start, end) for name, called in _NO_WORDS.items()
             for start, end in masked_spans(printed).get(name, ())]  # fmt: skip
    spans += [("the code", start, end) for start, end in _code_spans(printed)]
    held = []
    for called, start, end in spans:
        said = printed[start:end]
        if called == "the address":
            said = said.lstrip(_OPENS).rstrip(_CLOSES)
        held.append((called, said))
    return held, blank(printed, [(start, end) for _called, start, end in spans])


def _ended(held: list[tuple[str, str]], other: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """`held`, with each address that is one of `other` but for the Japanese or Chinese that goes
    on after it cut to that one. An address can hold such letters too, so no other is cut."""
    there = set(other)
    ended = [(called, _GOES_ON.sub("", said).rstrip(_CLOSES)) if called == "the address" else
             (called, said) for called, said in held]  # fmt: skip
    return [one if one in there or short not in there else short
            for one, short in zip(held, ended, strict=True)]  # fmt: skip


def _found(patterns: tuple[re.Pattern[str], ...], text: str) -> list[str]:
    return [name for pattern in patterns for name in pattern.findall(text)]


def _known_as(name: str) -> str:
    """A name with a figure in it by its letters and figures: the same with other capitals, however
    its parts are joined, with a figure set low or high, and with an s that makes it more than
    one."""
    plain = re.sub(r"[-~^*\\ \u2010\u2011]", "", name).casefold()
    return re.sub(r"(?<=[0-9])s$", "", plain)


def _to_the_letter(path: Path, before: str, after: str, *, translated: bool) -> list[Finding]:
    """What is no word and stands more or fewer times than it did. In a translation a name with a
    figure in it is said and not refused: HIV-1 is VIH-1 in French, and its figure is held."""
    from manuscript_guard.reworded import _times

    (was, words_was), (now, words_now) = _no_words(before), _no_words(after)
    stood, stands = Counter(_ended(was, now)), Counter(_ended(now, was))
    typed = {one: one[1] for one in (*stood, *stands)}
    wrote_was, wrote_now = (Counter(map(_known_as, _found(_WRITTEN, words)))
                            for words in (words_was, words_now))  # fmt: skip
    for name in _found(_NAMED, words_now) + _found(_NAMED, words_was):
        one = ("the name", _known_as(name))
        typed[one] = name.rstrip("~^")
        stood[one], stands[one] = wrote_was[one[1]], wrote_now[one[1]]
    return [
        Finding("REWORDED", code, say(
            "{called} '{what}' stood {before} before the edit, and stands {now} now",
            called=one[0], what=cut(typed[one], _SAID),
            before=_times(stood[one]) if stood[one] else "nowhere",
            now=_times(stands[one]) if stands[one] else "nowhere",
        ), WARN if translated and one[0] == "the name" else FAIL, path)
        for code, more in (("verbatim-lost", stood - stands), ("verbatim-new", stands - stood))
        for one in more
    ]  # fmt: skip


def _from_nowhere(folder: Path, path: Path, before: str, after: str) -> list[str]:
    """What `after` uses that `before` did not and the paper has not, each said."""
    from manuscript_guard.contracts import load_project
    from manuscript_guard.reworded import BINDING, CITATION, facts
    from manuscript_guard.usable import usable

    project, _report = load_project(folder)
    was, now = ({kind: Counter(one.text[len(one.relation) :] for one in facts(text)
                               if one.kind == kind) for kind in (BINDING, CITATION)}
                for text in (before, after))  # fmt: skip
    said = []
    added = {kind: list(now[kind] - was[kind]) for kind in (BINDING, CITATION)}
    if any(added.values()):
        has = {kind: {one["name"] for one in listed} for kind, listed in usable(project).items()}
        said += [f"there is no {{{{{name}}}}}" for name in added[BINDING]
                 if name not in has["results"]]  # fmt: skip
        said += [f"references.bib has no {key}" for key in added[CITATION]
                 if key not in has["works"]]  # fmt: skip
    typed = _typed(project, path, after) - _typed(project, path, before)
    return said + [f"{number} is typed by hand and bound to no source" for number in typed]


def _typed(project, path: Path, text: str) -> Counter[str]:
    """The numbers typed in a text that G2 would hold to a source, as each is typed; and what it
    finds against a listing, which it reads as code, by what it says."""
    from manuscript_guard.classify import UNCLASSIFIED, Classifier
    from manuscript_guard.gates.numbers import _markdown_read
    from manuscript_guard.text.tokens import find_atoms

    classifier = Classifier.load(project.extra_conventions, project.extra_terms)
    read = _markdown_read(path, text)
    scan = read.scan(classifier)
    found = Counter(
        atom.text for atom in find_atoms(text, read.masked)
        if classifier.classify_under(atom, read.chains(atom.start), scan).kind == UNCLASSIFIED
    )  # fmt: skip
    found.update(one.message for one in read.code(classifier).failures)
    return found


# ------------------------------------------------------------------------ taken in parts

#: What is taken or left whole: a binding, a citation, a word, a space, a mark; and in Chinese and
#: Japanese, which put no space between words, a character.
_WHOLE = re.compile(
    r"\{\{[^{}\n]*\}\}|\[[^\[\]\n]*@[^\[\]\n]*\]|[\u3005-\u30ff\u3400-\u9fff]"
    r"|[^\W\u3005-\u30ff\u3400-\u9fff]+|\s+|[^\w\s]"
)


#: Past this many pairs of a word that stood there and one that would, only the rarer words are
#: matched: the same few said over and over take minutes to match each to each.
_PAIRS = 1_000_000


@dataclass(frozen=True)
class Part:
    """A stretch of a change: what stood there, and what would. They are the same where nothing
    changes."""

    was: str
    now: str


def parts(passage: str, words: str) -> list[Part]:
    """The change from `passage` to `words`, cut where one difference can be taken without the
    next. Joined, each side of them is what it was. A space holds no two of them apart: it is
    matched beside a word that stays, and never alone."""
    old, new = _WHOLE.findall(passage), _WHOLE.findall(words)
    matched = SequenceMatcher(str.isspace, old, new, autojunk=len(old) * len(new) > _PAIRS)
    return [Part("".join(old[start:end]), "".join(new[to:last]))
            for _tag, start, end, to, last in matched.get_opcodes()]  # fmt: skip


def taken(passage: str, proposed: str, words: str) -> str:
    """How a person took what was `proposed` for `passage`, by the `words` they took: as it was
    proposed, some of its parts and not the rest, or in words of their own."""
    if words == proposed:
        return WHOLE
    reached = {0}
    for part in parts(passage, proposed):
        reached = {at + len(side) for at in reached for side in {part.was, part.now}
                   if words.startswith(side, at)}  # fmt: skip
    return IN_PART if len(words) in reached else CHANGED


__all__ = [
    "A_KEY", "CANNOT_TELL", "DRAFTING", "EDITING", "FACTS", "MADE_UP", "MALFORMED", "MOST",
    "NOT_ONCE", "NOT_READ", "NO_CHANGE", "NO_PLACE", "TRANSLATION", "Edit", "Made", "NotMade",
    "Part", "UNSEEN", "made", "parts", "taken", "told",
]  # fmt: skip
