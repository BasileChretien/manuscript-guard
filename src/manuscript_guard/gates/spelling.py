"""G14, its third reading — one English.

A paper is in British or in American spelling, and `paper.yaml` says which, or where it
says none, the paper's spellings do. A manuscript written by several hands, or revised
from a draft in the other spelling, ends up with "colour" on one page and "color" on the
next, and a copy-editor finds each one by eye. This reading finds them by list: the words
one usage writes and the other does not, from VarCon (Kevin Atkinson and Benjamin Titze),
cut down to what a check needs by `tools/derive_spelling_variants.py`.

**A paper that declares no English is held to the one its spellings show** (Basile,
2026-10-23). Of fourteen American papers checked under the `en-GB` that `init` used to
write for everyone, seven were told they broke it. The words each English writes and the
other does not are counted, the paper takes the English of the more, and where they are
level, the English of the first; an `-ize` both write counts for neither. The words of the
fewer are then reported as in a paper that declared the more, and `spelling-not-as-declared`
is never given, since nothing was declared.

**One word repeated does not decide it** (Basile, 2026-11-23). Where the more are a single
different word and the other English has three or more different words, the paper is in the
other English: "grey" ten times does not make British a paper with eight American words.
Nothing broader: a count of different words would lose true findings. A declared English is
not touched, and two Englishes level have no majority, so the first word still decides. The
one word is reported, and not respelt, since the paper's count says otherwise. In counting
different words (2026-11-24), a word with -s, -es, -ed or -ing, or -ies or -ied for its "y",
is that word, on both sides, and a word of the list's kind `ise` is none of the three, since
its spelling in `-ize` is correct British too.

Three findings, all warnings:

* `spelling-variant`: a word in the other usage's spelling, once for the word, where it
  first stands, with how often.
* `spelling-not-as-declared`: the manuscript is mostly in the other spelling. One finding
  in place of a hundred, because the likelier mistake is the line in `paper.yaml`.
* `spelling-mixed`: a British paper that writes both "organise" and "randomized". British
  usage takes either ending, Oxford's being `-ize`, and one paper takes one.

**The list decides, and it is cautious.** A word is reported only where no line of VarCon
accepts it in the paper's English, so "program", "meter", "fetus", "sulfur" and "judgment"
are never reported in a British paper: each is accepted there, in one sense or as a
variant. A word the list does not hold is not read at all, and it is a list of general
English: it has "haemoglobin" and not "hyperglycaemia". Where it is wrong for a field, the
project lists the spellings it keeps under `language: accepted_spellings:`.

**A name keeps its spelling.** Only a word in lower case is read, or one with a capital
where a sentence, a heading, a list item or a table cell starts. "World Health
Organization" and "Centers for Disease Control" are written as they call themselves, in
any paper.

**So does a wording that is somebody else's.** The gate hands this reading the manuscript
without its contributions, acknowledgements, funding and competing-interests sections:
the role names there are CRediT's ("Conceptualization"), and a funder's sentence is the
funder's.

**A word with one spelling in the paper's English is an edit, at every place**
(`spelling_edits`), for the audit's copy in Track Changes: not where the list gives two, nor
where the paper's English is in doubt, as it is where one repeated word has the count
against three or more different words of the other English.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path

from manuscript_guard.corrections import Edit
from manuscript_guard.findings import WARN, Finding, Report
from manuscript_guard.gates.vocabulary import Passage, context, how_often, own_words
from manuscript_guard.said import ored, say
from manuscript_guard.text.masking import NUL

GATE = "G14"
DATA = Path(__file__).parent.parent / "data" / "spelling_variants.tsv"

BRITISH = "en-GB"
AMERICAN = "en-US"
_NAMES = {BRITISH: say("British"), AMERICAN: say("American")}
#: The kinds of row that are each usage's own.
_KINDS = {BRITISH: ("gb", "ise"), AMERICAN: ("us",)}

#: From this many spellings of the other usage, when they are used more than the paper's
#: own, the manuscript is taken to be in the other English and one finding says so.
MANY = 5
#: How many words that finding lists.
LISTED = 12
#: From this many different words of one English, a single word of the other does not make
#: the paper's English, however often it is repeated (Basile, 2026-11-23).
AGAINST_ONE_WORD = 3
#: The kinds that count toward those different words: not the kind `ise`, the words whose
#: American spelling in `-ize` is British too, so that a few strays of it say nothing of a
#: paper's English (Basile, 2026-11-24). A `gb` word that ends in `-ise` is outside that set
#: and counts: the American of "anaesthetise" is not British, and "prize" is another word.
_TOWARD_THE_THREE = {BRITISH: ("gb",), AMERICAN: ("us",)}
#: How many words the finding on the two endings quotes for each.
EXAMPLES = 5

_WORD = re.compile(r"[^\W\d_]+")
# What may stand between the start of a sentence and its first word.
_OPENING = " \t*_\"'(["
_OPENING += "\N{LEFT DOUBLE QUOTATION MARK}\N{LEFT SINGLE QUOTATION MARK}"
# After one of these a capital is the sentence's, or the table cell's.
_ENDS = ".?!:|"
# A list item's marker or a heading's, with what may stand before the first word.
_MARKER = re.compile(r"(?:[-+*]|\d{1,9}[.)]|#{1,6})[ \t][" + re.escape(_OPENING) + "]*")
#: How far back the start of a sentence is looked for.
_REACH = 200
# Markup the other readings have no reason to hide and this one does, since CSS and HTML
# are written in American: `<span style="color:red">`. An HTML tag; a block of attributes
# that holds a key, `{fig-align="center"}`, which the masking hides only where it opens
# with `.` or `#`; the label of a reference link and the line that defines it, which a
# footnote's text is not. Each alternative stops at the next character that could open
# another of its kind, so a line of unclosed ones is read once. A LaTeX command is not
# here: from `drafting` on, and where pandoc is installed, `check` fails a manuscript
# that holds one other than a macro's definition or a layout command. Its own name is
# skipped as any word after a backslash is; what it holds in its braces is read.
_MARKUP = re.compile(
    r"</?[A-Za-z][^<>\n]*>"
    r"|\{[^{}=\n]*=[^{}\n]*\}"
    r"|\]\[[^\]\n]*\]"
    r"|^[ ]{0,3}\[(?!\^)[^\]\n]+\]:[^\n]*",
    re.MULTILINE,
)


@lru_cache(maxsize=1)
def _variants() -> tuple[dict[str, tuple[str, str]], frozenset[str]]:
    """The list: each word's kind and what the other usage writes instead; and the `-ize`
    spellings of the words British usage also writes with `-ise`."""
    words: dict[str, tuple[str, str]] = {}
    rows = iter(DATA.read_text(encoding="utf-8").splitlines())
    for line in rows:
        if line and not line.startswith("#"):
            break  # the names of the columns
    for line in rows:
        word, kind, instead = line.split("\t")
        words[word] = (kind, instead)
    return words, frozenset(instead for kind, instead in words.values() if kind == "ise")


def opens_a_sentence(text: str, start: int) -> bool:
    """Does the word at `start` open a sentence, a heading, a list item or a table cell?
    A capital there is the sentence's; anywhere else it is taken for a name's."""
    floor = max(0, start - _REACH)
    line = text.rfind("\n", floor, start)
    if (line >= 0 or floor == 0) and _MARKER.fullmatch(text[line + 1 : start].lstrip(" \t")):
        return True
    breaks = 0
    for at in range(start - 1, floor - 1, -1):
        char = text[at]
        if char == "\n":
            breaks += 1
            if breaks == 2:
                return True
        elif char not in _OPENING:
            return char in _ENDS
    return floor == 0


def _prose(printed: str) -> str:
    """The manuscript's own words, with the markup this reading does not read hidden."""
    return _MARKUP.sub(lambda found: NUL * len(found.group(0)), own_words(printed))


def _in_an_identifier(text: str, start: int, end: int) -> bool:
    """`tumor_size` and `color2` are names somebody gave a variable, `color.csv` is a file,
    `info@color-lab.org` and `center@example.org` are addresses, and a word after a
    backslash is a macro's name or a folder's in a path: none is a word of the paper.
    `_color_`, with the underscores of emphasis around it, is one."""
    before = text[start - 1] if start else ""
    after = text[end] if end < len(text) else ""
    beyond = text[end + 1] if end + 1 < len(text) else ""
    if before.isdigit() or after.isdigit() or "@" in (before, after) or before == "\\":
        return True
    if before == "_" and start > 1 and text[start - 2].isalnum():
        return True
    return after in ("_", ".") and beyond.isalnum()


#: What to do with one word in the other English.
_RESPELL = say(
    "respell it, or list that one word under `language: accepted_spellings:` in paper.yaml if "
    "it is this field's spelling or a word of a name. This is its first use; the count is of "
    "the whole manuscript"
)


def _most_used(counts: dict[str, int], limit: int) -> list[str]:
    """The words used most, and among those used as often the ones met first."""
    return sorted(counts, key=lambda word: -counts[word])[:limit]


def _spellings(
    passages: Iterable[Passage], kept: set[str]
) -> list[tuple[int, Passage, int, str, str]]:
    """Each word of the list the paper writes as its own, in the order the reader meets
    them: the passage's place, the passage, the offset, the word in lower case, and its
    kind, "" for an `-ize` spelling both usages write."""
    words, with_ize = _variants()
    spelt = []
    for place, passage in enumerate(passages):
        text = _prose(passage.printed)
        for found in _WORD.finditer(text):
            word = found.group(0)
            key = word.lower()
            row = words.get(key)
            if (row is None and key not in with_ize) or key in kept or not word.isascii():
                continue
            if not word.islower() and not (
                word[1:].islower() and opens_a_sentence(text, found.start())
            ):
                continue
            if _in_an_identifier(text, found.start(), found.end()):
                continue
            spelt.append((place, passage, found.start(), key, row[0] if row is not None else ""))
    return spelt


#: How a paper that declares no English came to the one it is held to: by the more words, by
#: the first word of two Englishes level, or against one word repeated.
_MORE, _LEVEL, _ONE_WORD = "more", "level", "one word"


def _majority(spelt: list[tuple[int, Passage, int, str, str]]) -> tuple[str, bool] | None:
    """The English most of the words are in, and whether the two are level, in which case
    the English of the first word is taken. None where no word is either's: an `-ize`
    spelling both usages write says nothing."""
    counts = {
        variant: sum(kind in _KINDS[variant] for *_, kind in spelt) for variant in _NAMES
    }
    if not any(counts.values()):
        return None
    if counts[BRITISH] != counts[AMERICAN]:
        return max(counts, key=lambda variant: counts[variant]), False
    first = next(kind for *_, kind in spelt if kind)
    return (BRITISH if first in _KINDS[BRITISH] else AMERICAN), True


def _stem(word: str) -> str:
    """`word` without -s, -es, -ed or -ing, and without the "e" those take the place of:
    "colors", "colored" and "coloring" are "color", "analysed" and "analysing" "analys". A
    final "y" is read as the "i" of -ies and -ied: "enquiry" and "enquiries" are "enquiri"."""
    if word.endswith(("ings", "eds")):  # "colorings": a noun made of the -ing form
        word = word[:-1]
    if not word.endswith(("ss", "us", "is")):
        for ending in ("ing", "es", "ed", "s"):
            if word.endswith(ending) and len(word) - len(ending) >= 3:
                word = word[: -len(ending)]
                break
    if word.endswith("e") and not word.endswith("ae"):
        word = word[:-1]
    return word[:-1] + "i" if word.endswith("y") else word


def _one_word(key: str) -> tuple[str, str]:
    """What makes two spellings on the list one word: their stems, and those of what the
    other usage writes. Over the whole list this joins no two words, and leaves three forms
    apart from their base, whose other spelling is irregular or another word: "matts" are
    "mats" where "matt" is "matte" (`tests/test_spelling.py`)."""
    return _stem(key), _stem(_variants()[0][key][1].split("/")[0])


def _different_words(
    spelt: list[tuple[int, Passage, int, str, str]], kinds: tuple[str, ...]
) -> int:
    """How many different words of these kinds the paper writes, a word's forms as one."""
    return len({_one_word(key) for *_, key, kind in spelt if kind in kinds})


def _one_word_outvotes(spelt: list[tuple[int, Passage, int, str, str]], more: str) -> bool:
    """Are the words of `more`, the English with the more uses, one word repeated, against
    three or more different words of the other, those of the kind `ise` not counted?"""
    fewer = AMERICAN if more == BRITISH else BRITISH
    return (_different_words(spelt, _KINDS[more]) == 1
            and _different_words(spelt, _TOWARD_THE_THREE[fewer]) >= AGAINST_ONE_WORD)  # fmt: skip


def _held_to(spelt: list[tuple[int, Passage, int, str, str]]) -> tuple[str, str] | None:
    """The English a paper that declares none is held to, and how it was come to: `_MORE`,
    `_LEVEL` or `_ONE_WORD`. None where no word is either's."""
    taken = _majority(spelt)
    if taken is None:
        return None
    more, level = taken
    if level:
        return more, _LEVEL
    if _one_word_outvotes(spelt, more):
        return (AMERICAN if more == BRITISH else BRITISH), _ONE_WORD
    return more, _MORE


def _not_as_declared(declared: bool, different: int, other: int, own: int) -> bool:
    """Is the paper mostly in the other English than it declares, so that the likelier
    mistake is the declaration: `different` words of the other's, used `other` times, to
    `own` of its own?"""
    return declared and different >= MANY and other > own


def spelling_edits(
    passages: Iterable[Passage], variant: str | None, accepted: Iterable[str]
) -> list[Edit]:
    """Each word `spelling-variant` reports respelt in the paper's English, at every place
    it stands, where the list gives one spelling for it: "colour" becomes "color", and
    "Colour" opening a sentence "Color". Not a word inside a quotation set inline, which is
    somebody else's or a title's. Nothing where the paper's English is in doubt: a
    paper mostly in the other English than it declares, whose declaration is likelier
    wrong, or one that declares none and has as many words in each, or whose more are one
    word repeated against three or more different words of the other."""
    declared = variant is not None
    if declared and (not isinstance(variant, str) or variant not in _NAMES):
        return []
    words, _with_ize = _variants()
    kept = {word.lower() for word in accepted if isinstance(word, str)}
    spelt = _spellings(passages, kept)
    if not declared:
        taken = _held_to(spelt)
        if taken is None or taken[1] != _MORE:
            return []
        variant = taken[0]
    others = _KINDS[AMERICAN if variant == BRITISH else BRITISH]
    theirs = [(passage, start, key) for _place, passage, start, key, kind in spelt
              if kind in others]  # fmt: skip
    own = sum(1 for *_, kind in spelt if kind and kind not in others)
    if _not_as_declared(declared, len({key for *_, key in theirs}), len(theirs), own):
        return []
    edits = []
    for passage, start, key in theirs:
        spelt = _one_spelling(words[key][1])
        if spelt is None or _in_a_quotation(passage.text, start):
            continue
        end = start + len(key)
        edits.append(Edit("spelling-variant", passage, start, end,
                          _cased(passage.text[start:end], spelt), (start, end)))  # fmt: skip
    return edits


#: The double marks a quotation is opened and closed with inline, curly.
_OPENS, _CLOSES = "\N{LEFT DOUBLE QUOTATION MARK}", "\N{RIGHT DOUBLE QUOTATION MARK}"
#: A single mark that may open a quotation, at the start of what follows it, and one that
#: may close one, at the end of what stands before it: an apostrophe inside a word, "don't",
#: "the study's", is neither. One after a plural, "the patients' records", may close, and
#: one opening a word, "'tis", may open, as may one after a bracket, a mark of emphasis or
#: a dash, "('tumor color')" (rounds 3 and 4 of #636).
_SINGLE_OPENS = re.compile(r"(?<![\w'\N{RIGHT SINGLE QUOTATION MARK}])"
                           r"['\N{LEFT SINGLE QUOTATION MARK}](?=\S)")
_SINGLE_CLOSES = re.compile(r"(?<=\S)['\N{RIGHT SINGLE QUOTATION MARK}](?!\w)")


def _in_a_quotation(text: str, start: int) -> bool:
    """Is the word at `start` inside a quotation its paragraph sets inline: opened with
    double marks and not closed before it, `as "Colour vision in tumour cells" reported`, or
    between a single mark that may open one before it and one that may close one after it,
    `as 'Does tumor color matter?' asked`? Its words are somebody else's, or a title's, and
    an edit keeps them; the finding still counts them (rounds 1 to 3 of #636). Single marks
    are read loosely, as holding an edit back costs only the edit."""
    opened = text.rfind("\n\n", 0, start) + 1
    ended = text.find("\n\n", start)
    ended = len(text) if ended < 0 else ended
    before = text[opened:start]
    if before.count('"') % 2 == 1 or before.count(_OPENS) > before.count(_CLOSES):
        return True
    # Read to the paragraph's end: a mark that opens looks at what follows it.
    opens = any(found.start() < start for found in _SINGLE_OPENS.finditer(text, opened, ended))
    return opens and _SINGLE_CLOSES.search(text, start, ended) is not None


def _one_spelling(instead: str) -> str | None:
    """The one spelling the list gives in the paper's English, or None where it gives two,
    "anaesthetise/anaesthetize", which is the author's to choose."""
    forms = instead.split("/")
    return forms[0] if len(forms) == 1 else None


def _cased(typed: str, spelt: str) -> str:
    """`spelt` with the capital `typed` opens with: a word is read in lower case, or with a
    capital where a sentence starts."""
    return spelt if typed.islower() else spelt[:1].upper() + spelt[1:]


def judge_spelling(
    passages: Iterable[Passage], variant: str | None, accepted: Iterable[str], paper: Path
) -> Report:
    """The findings of the spelling reading, for a paper in `variant`, or where that is
    None, a paper that declares no English: it is then held to the one most of its words
    are in (Basile, 2026-10-23), unless those are one word repeated against three or more
    different words of the other (2026-11-23). `accepted` are the spellings the project
    keeps whatever the list says; `paper` is the file that names the variant, for the
    finding about it."""
    nothing = Report((), {"spelling_own": 0, "spelling_other": 0})
    declared = variant is not None
    if declared and (not isinstance(variant, str) or variant not in _NAMES):
        # The schema reports an `english_variant` that is neither; a list is not even a
        # key to look up, and the gate's other readings are not to fall with this one.
        return nothing
    words, with_ize = _variants()
    kept = {word.lower() for word in accepted if isinstance(word, str)}
    spelt = _spellings(passages, kept)
    how = _MORE
    if not declared:
        taken = _held_to(spelt)
        if taken is None:
            return nothing
        variant, how = taken
    british = variant == BRITISH
    other_variant = AMERICAN if british else BRITISH
    others = _KINDS[other_variant]

    first: dict[str, tuple[Passage, int]] = {}
    times: dict[str, int] = {}
    own = 0
    endings: dict[str, dict[str, int]] = {"ise": {}, "ize": {}}
    # For each ending, where it first stands: the passage's place, the offset, the word.
    ending_first: dict[str, tuple[int, int, Passage, str]] = {}

    for place, passage, start, key, kind in spelt:
        if kind in others:
            times[key] = times.get(key, 0) + 1
            first.setdefault(key, (passage, start))
            continue
        own += kind != ""
        # Only a British paper comes this far with a word in -ise: in an American
        # one it is the other usage's, and was counted above.
        ending = "ise" if kind == "ise" else ("ize" if key in with_ize else "")
        if ending:
            endings[ending][key] = endings[ending].get(key, 0) + 1
            ending_first.setdefault(ending, (place, start, passage, key))

    findings: list[Finding] = []
    other = sum(times.values())
    theirs, ours = _NAMES[other_variant], _NAMES[variant]
    if declared:
        english = say("this paper is in {ours} English", ours=ours)
    elif how == _LEVEL:
        english = say(
            "paper.yaml declares no English, and the paper has as many words in {ours} "
            "spelling as in {theirs}, {count} of each, the first in {ours}",
            ours=ours,
            theirs=theirs,
            count=own,
        )
    elif how == _ONE_WORD:
        different = _different_words(spelt, _TOWARD_THE_THREE[variant])
        english = say(
            "paper.yaml declares no English, and the paper has {count} words in {ours} "
            "spelling, {different} different ones apart from -ise forms of words both "
            "Englishes write with -ize, to this one word in {theirs}"
            if british and any(kind == "ise" for *_, kind in spelt)
            else "paper.yaml declares no English, and the paper has {count} words in {ours} "
            "spelling, {different} different ones, to this one word in {theirs}",
            count=own,
            ours=ours,
            different=different,
            theirs=theirs,
        )
    else:
        english = say(
            "paper.yaml declares no English, and the paper has {count} words in {ours} "
            "spelling to {other} in {theirs}",
            count=own,
            ours=ours,
            other=other,
            theirs=theirs,
        )

    # Declaring none, there is no setting to be told of, even where one word of the other
    # English is used more often than the paper's own.
    if _not_as_declared(declared, len(times), other, own):
        listed = _most_used(times, LISTED)
        respell = [
            say(
                "{word} ({instead}, {times})",
                word=word,
                instead=ored(words[word][1].split("/")),
                times=how_often(times[word]),
            )
            for word in listed
        ]
        findings.append(
            Finding(
                gate=GATE,
                code="spelling-not-as-declared",
                severity=WARN,
                message=say(
                    "{count} words are in {theirs} spelling ({different} different ones) and "
                    "{own} in {ours}; paper.yaml says english_variant: {variant}",
                    count=other,
                    theirs=theirs,
                    different=len(times),
                    own=own,
                    ours=ours,
                    variant=variant,
                ),
                path=paper,
                hint=say(
                    "if the paper is in {theirs} English, set english_variant: {variant}. If it "
                    "is not, respell them, the most used first: {words}, and {more} more. Once "
                    "they are the fewer, each is reported where it stands"
                    if len(times) > len(listed)
                    else "if the paper is in {theirs} English, set english_variant: {variant}. "
                    "If it is not, respell them, the most used first: {words}. Once they are "
                    "the fewer, each is reported where it stands",
                    theirs=theirs,
                    variant=other_variant,
                    words=respell,
                    more=len(times) - len(listed),
                ),
                subject=variant,
            )
        )
    else:
        for key, (passage, offset) in first.items():
            instead = ored([repr(form) for form in words[key][1].split("/")])
            findings.append(
                Finding(
                    gate=GATE,
                    code="spelling-variant",
                    severity=WARN,
                    message=say(
                        "{word} is the {theirs} spelling of {instead}, used {times}; {english}",
                        word=repr(key),
                        theirs=theirs,
                        instead=instead,
                        times=how_often(times[key]),
                        english=english,
                    ),
                    path=passage.path,
                    line=passage.line_of(offset),
                    context=context(passage.text, offset, len(key)),
                    hint=_RESPELL
                    if declared
                    else say(
                        "{respell}. If the paper is in {theirs} English, set english_variant: "
                        "{variant} in paper.yaml",
                        respell=_RESPELL,
                        theirs=theirs,
                        variant=other_variant,
                    ),
                    subject=key,
                    at=offset,
                    span=(offset, offset + len(key)),
                )
            )

    with_s, with_z = (sum(endings[ending].values()) for ending in ("ise", "ize"))
    if with_s and with_z:
        # The ending used less is the one to change; where they are level, the later one.
        if with_s == with_z:
            fewer = max(ending_first, key=lambda ending: ending_first[ending][:2])
        else:
            fewer = "ise" if with_s < with_z else "ize"
        _, offset, passage, key = ending_first[fewer]
        quoted = {
            ending: [repr(word) for word in _most_used(endings[ending], EXAMPLES)]
            for ending in endings
        }
        findings.append(
            Finding(
                gate=GATE,
                code="spelling-mixed",
                severity=WARN,
                message=say(
                    "both endings are used: -ise {s_times} ({s_words}) and -ize {z_times} "
                    "({z_words})",
                    s_times=how_often(with_s),
                    s_words=quoted["ise"],
                    z_times=how_often(with_z),
                    z_words=quoted["ize"],
                ),
                path=passage.path,
                line=passage.line_of(offset),
                context=context(passage.text, offset, len(key)),
                hint=say(
                    "British spelling takes either ending and a paper takes one; Oxford "
                    "spelling is -ize. This is the first word in {ending}, the ending used "
                    "less, or the later one, since they are level"
                    if with_s == with_z
                    else "British spelling takes either ending and a paper takes one; Oxford "
                    "spelling is -ize. This is the first word in {ending}, the ending used less",
                    ending=f"-{fewer}",
                ),
                # Both endings: which is used less changes with a count, the finding not.
                subject="-ise/-ize",
                at=offset,
                span=(offset, offset + len(key)),
            )
        )

    return Report(tuple(findings), {"spelling_own": own, "spelling_other": other})
