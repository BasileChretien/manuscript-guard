"""A change to one passage of the paper's text that is in no file yet: what it would make of the
text, and whether that may be.

The app's assistant proposes changes, and a person takes one whole, in part, or in their own words
(`proposals.py`). `made` is asked each time, of the text as it would then be: taking one sentence of
three can lose a number that the three together kept.

**Where it goes.** In a file that `proposed.asked` allows, and where its passage stands there once,
to the letter. A passage that is there twice says nothing of which is meant.

**What it may do to the numbers.** Other words for a passage, or a translation of it, leave each
number and citation as it is (`reworded`), and to the letter what is no word: code, an address, a
label, a note's mark, and a name with a figure in it, the I21 of a diagnosis. A new sentence may use
a result and a work there is, and may leave one out: each of those is named above the change. It may
use none that is nowhere: not a result, a table or a citation that the paper has not, and not a
number typed by hand that G2 would hold it to. G2 lets some through, the 95 of an interval or the 19
of COVID-19, and these are named too, since nothing but the person's eye stands between a dose the
model made up and the paper. So is an address, which may be that of a work or of the paper's own
data. No change writes a binding that is none.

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
    report = report.with_findings(*_to_the_letter(path, before, after))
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
#: A name with a figure in it: I21, J21.9, CYP2D6, COVID-19, rs1801133, CO~2~, the HT2A of 5HT2A.
#: In Japanese it may stand against the letter before it.
_NAMED = re.compile(
    r"(?<![A-Za-z\u0370-\u03ff])[A-Za-z\u0370-\u03ff]+[-~^]?[0-9][A-Za-z0-9~^]*(?:\.[0-9]+)*"
)
#: How many characters of a thing are said.
_SAID = 80


def _held(text: str) -> list[tuple[tuple[str, str], str]]:
    """What stands in a text to the letter, each by what it is called and what it is known by, and
    as it is typed. A code is the same with other capitals, without its hyphen, with a figure set
    low or high, and with an s that makes it more than one."""
    from manuscript_guard.text.masking import _code_spans, blank, blank_comments, masked_spans

    printed = blank_comments(text)
    spans = [(called, start, end) for name, called in _NO_WORDS.items()
             for start, end in masked_spans(printed).get(name, ())]  # fmt: skip
    spans += [("the code", start, end) for start, end in _code_spans(printed)]
    held = []
    for called, start, end in spans:
        said = printed[start:end]
        said = said.strip(" ()<>.,;:]") if called == "the address" else said
        held.append(((called, said), said))
    for found in _NAMED.findall(blank(printed, [(start, end) for _called, start, end in spans])):
        plain = re.sub(r"[-~^]", "", found).casefold()
        held.append((("the code", re.sub(r"(?<=[0-9])s$", "", plain)), found.rstrip("~^")))
    return held


def _to_the_letter(path: Path, before: str, after: str) -> list[Finding]:
    """What is no word and stands more or fewer times than it did."""
    from manuscript_guard.reworded import _times

    was, now = _held(before), _held(after)
    stood, stands = (Counter(name for name, _typed in held) for held in (was, now))
    typed = {**dict(now), **dict(was)}
    return [
        Finding("REWORDED", code, say(
            "{called} '{what}' stood {before} before the edit, and stands {now} now",
            called=name[0], what=cut(typed[name], _SAID),
            before=_times(stood[name]) if stood[name] else "nowhere",
            now=_times(stands[name]) if stands[name] else "nowhere",
        ), FAIL, path)
        for code, more in (("verbatim-lost", stood - stands), ("verbatim-new", stands - stood))
        for name in more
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
