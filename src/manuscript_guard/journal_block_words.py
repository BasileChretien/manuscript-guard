"""Whether a page's words say the value a model gives a rule on a box, the graphical abstract or the
figures' files. What `journal_words` is for the rules of the paper's text, this is for those of
`journal_blocks`, and it is as strict: what the words do not say is not proposed, and the person
finds it on the page.

Three things are asked of them.

They are about the block. They name it, or they name no other and it is what the page named last
before them: "three to five bullet points" alone may be of the highlights or of the key points.

A number is a measure of theirs (`text/measures`) in the rule's unit, on its side and along its
axis. So the 5 of "3 to 5 bullet points" is the most items, and no other rule's number. And it is of
the block: what is named last before it is not the abstract, the main text or the like.

Of several numbers that are each for a kind of figure, or for letters and for lines, each goes with
its own: "300 dpi for photographs, 1,000 dpi for line art" gives line art no 300.

What is no number, whether the journal requires it, a kind of file, where it goes, is looked for in
closed lists, in English. Where the words say both of two, they say neither. Of kinds of file, the
value has each that the words take, since a list that leaves one out forbids it.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping

from manuscript_guard.journal_blocks import ARTWORK, BOXES, GRAPHICAL
from manuscript_guard.journal_words import _said
from manuscript_guard.literature.sources import normalise
from manuscript_guard.text.measures import (
    _COUNTS,
    CHARACTERS,
    DPI,
    HEIGHT,
    ITEMS,
    LABELS,
    LEAST,
    MB,
    MM,
    MOST,
    PIXELS,
    POINTS,
    WIDTH,
    WORDS,
    Measure,
    measures,
)


def _re(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


#: How a page names each box and each block. "This highlights the need" names no box, and an
#: "image" may be a figure or the graphical abstract.
_NAMES = {
    f"{BOXES}.highlights": r"\bhighlights\b(?! (?:the|that|how|why|an?|its|our)\b)"
    r"|\b(?:each|every|per|research|article) highlight\b",
    f"{BOXES}.key-points": r"\bkey[ -](?:points?|messages?|findings?)\b",
    f"{BOXES}.research-in-context": r"\bresearch in context\b",
    f"{BOXES}.plain-language-summary": r"\bplain[ -](?:language|english)\b"
    r"|\blay(?:person's)? (?:summary|summaries|abstracts?)\b",
    GRAPHICAL: r"\b(?:graphical|visual) (?:abstracts?|summary|summaries)\b"
    r"|\btoc (?:graphic|image)\b",
    ARTWORK: r"\bfigures?\b|\bartwork\b|\billustrations?\b|\bphotographs?\b"
    r"|\bhalf-?tones?\b|\bline[ -](?:art|drawings?)\b|\bgraphs?\b",
}
_NAMED = {own: _re(name) for own, name in _NAMES.items()}
#: A number as a page writes a few of something, "3" or "three".
_A_NUMBER = rf"(?:[0-9]+|{'|'.join(_COUNTS)})\b"
#: How far before its words what they are about may have been named.
AROUND = 600
#: The figures, where the words of another block name them. "One figure" may be what a graphical
#: abstract is.
_FIGURES = _re(r"\bfigures\b|\bartwork\b")
#: What else a page counts the words, the characters and the size of. "Three statements of one
#: sentence each" are items of a box, and no statement of anything.
_ELSEWHERE = (
    r"(?<!graphical )(?<!visual )(?<!lay )\babstracts?\b|\b(?:main|body|full) text\b|\btitles?\b"
    r"|\bpages?\b|\btables?\b|\breferences?\b|\bkey ?words?\b|\b(?:cover(?:ing)?|main) letter\b"
    r"|\bstatements?\b(?= of (?!one\b|two\b|three\b|a (?:single )?sentence\b|up to|at most"
    r"|(?:no|not) more|[0-9]))|\bvideos?\b"
)
#: What a page counts the words and the size of too, where no block is named after it: "papers have
#: up to 5,000 words", and not "a summary of the paper has up to 200".
_THE_PAPER = (r"\b(?:papers?|articles?|manuscripts?|submissions?|reports?|reviews?|editorials?"
              r"|stud(?:y|ies))\b")
_BY_THE_WAY = _re(r"\b(?:of|for|with|in|to|from|by|beside|after|before) (?:[a-z-]+ ){0,3}?"
                  rf"(?:{_THE_PAPER})")
#: The parts of a paper whose heading ends what a page says of a box. "A summary of the article" is
#: what a graphical abstract is, and "beside the abstract" says where one stands.
_PARTS = _re(
    r"(?<!graphical )(?<!visual )(?<!lay )\babstracts?\b"
    r"|(?<!graphical )(?<!visual )(?<!lay )(?<!language )(?<!english )(?<!\ba )(?<!short )"
    r"(?<!brief )"
    r"\bsummary\b(?! of\b)"
    r"|\b(?:main|body|full) text\b|\btitle page\b|\bcover(?:ing)? letter\b|\bkey ?words\b"
    r"|\breferences\b|\bstatements?\b(?! (?:of|that)\b)"
)
#: The same of what stands beside the figures.
_BESIDE_FIGURES = _re(rf"{_PARTS.pattern}|\btables?\b|\bvideos?\b|\baudio\b|\bmulti-?media\b"
                      r"|\bsupplement(?:s|al|ary)?\b|\bsupporting information\b|\bequations?\b"
                      r"|\bdata\b|\bappendi(?:x|ces)\b")  # fmt: skip
#: The most words of a line that is a heading, and what none has in it.
_HEADING_WORDS = 7
_NO_HEADING = re.compile(r"[0-9.;:,!?\u2022*]")
#: What a heading has about it: "3.2 Running title", "Running title:".
_ABOUT_HEADING = re.compile(r"^(?:[0-9]{1,2}(?:\.[0-9]{1,2}){0,3}[.)]? )?(.*?) ?:?$")
_PLACED = _re(r"\b(?:of|for|with|in|to|from|by|beside|after|before|and|or|than)"
              r" (?:(?:the|an?|your|its|their) )?"
              rf"(?:[a-z-]+ )?(?:{_PARTS.pattern})")
_ALT_TEXT = r"\balt(?:ernative)?[ -]texts?\b"
#: Of the size of letters in a figure, and of the words in a box or a graphical abstract, what goes
#: with it and is not in it.
_ELSEWHERE_OF = {
    "min_text_pt": r"|\blegends?\b|\bcaptions?\b",
    "max_words": rf"|\blegends?\b|\bcaptions?\b|{_ALT_TEXT}",
}
#: Figures that the rules on the paper's own are not about.
_SUPPLEMENT = _re(r"\bsupplement(?:ary|al)?\b|\bsupporting information\b|\bonline[ -]only\b")

#: Each rule that is a number: its unit, the side it is the limit on, and the axis it is along.
_NUMBERS: dict[str, tuple[str, str | None, str | None]] = {
    "items_min": (ITEMS, LEAST, None),
    "items_max": (ITEMS, MOST, None),
    "item_max_chars": (CHARACTERS, MOST, None),
    "item_max_words": (WORDS, MOST, None),
    "max_words": (WORDS, MOST, None),
    "max_labels": (LABELS, MOST, None),
    "alt_text_max_chars": (CHARACTERS, MOST, None),
    "legend_words": (WORDS, MOST, None),
    "width_px": (PIXELS, None, WIDTH),
    "height_px": (PIXELS, None, HEIGHT),
    "min_width_px": (PIXELS, LEAST, WIDTH),
    "min_height_px": (PIXELS, LEAST, HEIGHT),
    "min_dpi": (DPI, LEAST, None),
    "max_dpi": (DPI, MOST, None),
    "max_file_mb": (MB, MOST, None),
    "widths_mm": (MM, None, WIDTH),
    "max_height_mm": (MM, MOST, HEIGHT),
    "min_text_pt": (POINTS, LEAST, None),
    "min_line_pt": (POINTS, LEAST, None),
}
#: The limits that a number with no side named does not give: "1,200 pixels wide" is the width, and
#: not the least of one.
_SIDE_NAMED = frozenset({"min_width_px", "min_height_px", "max_dpi"})
#: What the words name beside the number of a rule.
_OF = {"alt_text_max_chars": _re(_ALT_TEXT), "legend_words": _re(r"\b(?:legends?|captions?)\b")}
_EACH = _re(r"\b(?:each|per|every)\b"
            r"|(?<!of )(?<!in )\ban? (?:sentence|statement|point|bullet|item|highlight|message)\b")
#: An item that has the number that follows: "bullet points of no more than 20 words", "bullets must
#: not exceed 20 words". After a comma the number may be of them all.
_ITEM_OF = _re(r"(?:\bbullets?|(?<!key )\bpoints?|\bstatements?|(?<!key )\bmessages?|\bsentences?"
               r"|\bitems?)"
               r" (?:of|with|having|containing|have|has|contain|must|should|may|can|need|is|are)\b"
               r"[^,;:]*$")
_ONE_ITEM = _re(r"\b(?:each|every|per|an?) (?:[a-z-]+ )?(?:bullet|point|item|highlight|statement"
                r"|message|one)\b|\bsentences? each\b")
#: What the words count, past the second number of a pair: "one to two sentences".
_SENTENCES = _re(rf"^\W*(?:(?:(?:to|or|and) )?{_A_NUMBER} )?(?:[a-z]+ )?sentences?\b")
#: What stands between the two numbers of a pair.
_OF_A_PAIR = _re(r"^\W*(?:to|or|and)?\W*$")
_ALL = _re(r"\b(?:in total|in all|altogether|together|overall|total)\b")
_LETTERS = _re(r"\b(?:text|fonts?|letter(?:s|ing)?|type ?(?:size|face)?|characters?|labels?)\b")
_LINES = _re(r"\b(?:lines?|rules?|strokes?)\b(?![ -](?:art|drawings?|illustrations?))")
_KINDS = {
    "halftone": r"\bhalf-?tones?\b|\bphoto(?:graph)?s?\b|\bcontinuous[ -]tones?\b",
    "combination": r"\bcombin(?:ations?|ed)\b|\bmixed\b",
    "line_art": r"\bline[ -](?:art|drawings?|illustrations?|work)\b|\blineart\b",
}
_KIND = re.compile("|".join(f"(?P<{kind}>{way})" for kind, way in _KINDS.items()), re.IGNORECASE)
_SCREEN = _re(r"\b(?:screens?|monitors?|displays?|displayed|viewed|readable|legible)\b")
#: What takes back what a sentence says of what is required or asked for. "No more than" does not.
_AGAINST = _re(r"\b(?:not(?! exceed)"
               r"|no(?! (?:more|less|fewer|longer|larger|greater|higher|wider|taller)"
               r" than\b)|never|nor|neither|none|nobody|no-one|without|hardly|rarely|seldom|avoid"
               r"|cannot|except|other than|may have|might)\b|n't\b")
#: How a page asks for a resolution: a verb before the number, or "are required" after it.
_ASKS_FOR = _re(r"\b(?:must|should|needs?|requires?|required|minimum|recommend(?:s|ed)?"
                r"|resolution is|supply|submit|provide|send|save|use|prepare|scan|export|upload"
                r"|(?:is|are) (?:sent|supplied|submitted|provided|saved|prepared|scanned))\b")
_IS_ASKED = _re(r"\b(?:is|are) (?:required|needed|necessary|recommended|preferred|mandatory)\b")
_TOO_LOW = _re(r"\b(?:too (?:low|small|coarse)|insufficient|inadequate|unacceptable|unsuitable"
               r"|rejected|refused|returned|replaced)\b")
#: The words of a line that gives a resolution and says nothing else: "Photographs: 300 dpi".
_ITS_LINE = frozenset(re.findall(
    "[a-z]+",
    "figure figures image images picture pictures artwork illustration illustrations resolution "
    "resolutions halftone halftones half tone tones photo photos photograph photographs "
    "photographic continuous combination combinations combined mixed line lineart art drawing "
    "drawings work color colour gray grey grayscale greyscale scale black white graphical visual "
    "abstract abstracts file files format formats tif tiff jpg jpeg eps pdf png dpi ppi and or for "
    "of at in with to the a an all each both other respectively print size final is are",
))  # fmt: skip
_IN_ORDER = _re(r"\brespectively\b")

_MUST = r"(?:required|mandatory|compulsory|obligatory)"
_MAY = r"(?:optional|encouraged|welcome|invited|recommended)"
_GIVE = r"(?:submit|provide|include|supply|upload|send|have|contain|add|prepare|write)"
#: What makes a rule of some authors alone. Nobody can tell from the words whether it is this one's.
_ONLY = _re(r"\b(?:only|if|unless|on request)\b")
_GIVEN = r"(?:submitted|provided|included|supplied|uploaded|sent|given|added)"
#: Up to five words between a verb and what it is about: "provide three to five highlights", and not
#: "provide alt text for the graphical abstract".
_FEW = (r"(?: (?!(?:for|in|of|on|by|with|as|from|beside|after|before|describing)\b"
        rf"|to (?!{_A_NUMBER}|{_GIVE}\b))"
        r"[^ .;:!?]+){0,5}? ")
#: A word before "required" that leaves it what it says.
_HOW = r"(?:(?!(?:not|never|no|rarely|seldom|hardly|nor)\b)\w+ )?"
#: The same between an adjective and its noun, "a required graphical abstract". What is "required
#: for the graphical abstract" is something else.
_ITS = r"(?: (?!(?:for|in|of|on|by|with|to)\b)[^ .;:!?]+){0,3}? "
#: How a page says that it requires NAME, and that it only asks for it.
_REQUIRES = (
    rf"(?:NAME|\b(?:they|these|it|this)) (?:is|are|will be) {_HOW}{_MUST}\b(?! (?:that|to)\b)"
    rf"|NAME(?: for [^.;]{{1,60}}?)? must (?:also )?be {_GIVEN}\b"
    rf"|NAME ?[(:,-]+ ?{_MUST}\b|\b{_MUST} ?[:,-]?{_ITS}NAME"
    rf"|(?<!no longer )\b(?:must|needs? to|ha(?:s|ve) to) (?:also )?{_GIVE}{_FEW}NAME"
    rf"|\b(?:requires?|must have){_FEW}NAME"
)
_ASKS = (
    rf"(?:NAME|\b(?:they|these|it|this)) (?:is|are) {_HOW}{_MAY}\b"
    rf"|(?:NAME|\b(?:they|these|it|this)) (?:is|are) not (?:\w+ )?(?:{_MUST}|necessary|needed)\b"
    rf"(?! (?:that|to|for)\b)"
    rf"|NAME ?[(:,-]+ ?{_MAY}\b|\b{_MAY} ?[:,-]?{_ITS}NAME"
    rf"|\b(?:may|can|could|encouraged to|invited to|welcome to|wish to) (?:also )?{_GIVE}{_FEW}NAME"
    rf"|\b(?:encourages?|invites?|welcomes?|recommends?){_FEW}NAME"
)
#: What goes on with what is asked for: "are encouraged but not required".
_BUT_NOT_REQUIRED = _re(rf"\b(?:but|and|though) (?:(?:is|are) )?not (?:\w+ )?"
                        rf"(?:{_MUST}|necessary|needed)\b(?! (?:that|to|for)\b)")
_FORMATS = {
    "tiff": r"\btiffs?\b|\btif\b",
    "eps": r"\beps\b|\bencapsulated postscript\b",
    "pdf": r"\bpdfs?\b",
    "png": r"\bpngs?\b",
    "jpeg": r"\bjpe?gs?\b",
    "svg": r"\bsvgs?\b",
}
_ALSO = {"tif": "tiff", "jpg": "jpeg"}
#: What turns down the kind of file before it, "PDF and PNG are not accepted", and not the one
#: before that, "TIFF is accepted, PDF is not accepted".
_REFUSED = _re(
    r"^(?:(?!\b(?:is|are|will|can)\b)[^.;:]){0,40}\b(?:(?:is|are|will) not|cannot be|can't be) "
    r"(?:be )?(?:accepted|allowed|supported|suitable|permitted|used)\b"
)
_GREY = r"(?:gr[ae]y(?:[ -]?scale)?|black[ -]and[ -]white)"
#: What a page says of colour that is for those who pay, or for some figures.
_AT_A_COST = _re(r"\b(?:only|if|unless|on request)\b"
                 r"|(?<!no )(?<!no extra )(?<!no additional )(?<!without )(?<!free of )"
                 r"\b(?:charges?|costs?|fees?|pay(?:ing|ment)?)\b")
#: What a sentence names where it says from when its rules hold, and not what else happens then.
_RULES = _re(r"\b(?:rules?|requirements?|guidelines?|specifications?|standards?|appl(?:y|ies))\b")
#: The values that are one word of a few, each with how a page says it.
_CHOICES: dict[str, dict[str, re.Pattern[str]]] = {
    "file": {
        "separate": _re(r"\bseparate(?:ly)?\b|\bfiles? of (?:its|their) own\b"),
        "manuscript": _re(r"\b(?:in|within|into|on) (?:the|your) (?:\w+ )?"
                          r"(?:manuscript|text|document|title page)\b"),
    },
    "print": {
        "colour": _re(r"\bprint\w*\b[^.;]*\bcolou?r\b|\bcolou?r\b[^.;]*\bprint\w*\b"),
        "greyscale": _re(rf"\bprint\w*\b[^.;]*\b{_GREY}\b|\b{_GREY}\b[^.;]*\bprint\w*\b"),
    },
    "applies_from": {
        "acceptance": _re(r"\b(?:after|once|upon|on|following|until|when)\b[^.;]{0,30}"
                          r"\baccept(?:ed|ance)\b"),
        "submission": _re(r"\b(?:at|on|upon|for|with)\b[^.;]{0,20}\bsubmission\b"),
    },
}  # fmt: skip


def says(rule: str, value: object, words: str, before: str = "") -> bool:
    """Whether `words` say the value of `rule`, one of `journal_blocks.KEYS`, `before` being the
    page up to them. Of a box, and of the resolution of each kind of figure, every field of it."""
    text = normalise(words)
    block, _dot, name = rule.partition(".")
    own = rule if block == BOXES else block
    if not _about(own, text, _by_lines(before)[-AROUND:]):
        return False
    if block == BOXES and isinstance(value, Mapping):
        return all(_field(own, field, held, text) for field, held in value.items()
                   if field not in ("id", "heading"))  # fmt: skip
    if name == "min_dpi" and isinstance(value, Mapping):
        return all(_resolution(kind, held, text) for kind, held in value.items())
    return _field(own, name, value, text)


def _about(own: str, text: str, before: str) -> bool:
    """Whether the words are about the block. Those of another are about it alone, but for the
    figures, which a page speaks of under every block."""
    others = [name for name in _NAMED if name not in (own, ARTWORK)]
    if any(_NAMED[name].search(text) for name in others) and (
        own == ARTWORK or not _NAMED[own].search(text)
    ):
        return False
    if own != ARTWORK and _FIGURES.search(text) and not _NAMED[own].search(text):
        return False
    if own == ARTWORK and _SUPPLEMENT.search(text):
        return False
    if _NAMED[own].search(text):
        return True
    flat = before.replace("\n", " ")
    at, last = _last_named(flat)
    if _under_another_heading(own, before, at if last is not None else None):
        return False
    if own == ARTWORK:
        return last in (own, None)
    placed = _PLACED.sub(lambda found: " " * len(found[0]), flat)
    return last == own and not _PARTS.search(placed, at)


def _by_lines(text: str) -> str:
    """The text with each line's white space folded, and no empty line. Where its last line ends,
    what comes next is on a line of its own."""
    lines = [line for line in map(normalise, text.splitlines()) if line]
    return "\n".join(lines) + ("\n" if lines and re.search(r"\n\s*\Z", text) else "")


def _under_another_heading(own: str, before: str, at: int | None) -> bool:
    """Whether a heading stands after the line on which the block was named last, at `at`, or
    anywhere where none was. Any ends a box. Under the figures a page has headings of their own,
    "Resolution", and there only that of another part of the paper does."""
    line = before.find("\n", at) if at is not None else -1
    if line < 0 and at is not None:
        return False
    return any(_is_heading(one) and (own != ARTWORK or _BESIDE_FIGURES.search(one))
               for one in before[line + 1 :].split("\n")[:-1])  # fmt: skip


def _is_heading(line: str) -> bool:
    """Whether a line is a few words with a capital first, no number and no stop, but for a number
    before them and a colon after. "Three to five bullet points" is a line of a list."""
    line = _ABOUT_HEADING.sub(r"\1", line)
    return (line[:1].isupper() and len(line.split()) <= _HEADING_WORDS
            and _NO_HEADING.search(line) is None and not measures(line))  # fmt: skip


def _last_named(before: str) -> tuple[int, str | None]:
    """The block that is named last, and where its name ends."""
    named = [(found.end(), name) for name, way in _NAMED.items()
             for found in way.finditer(before)]  # fmt: skip
    return max(named) if named else (0, None)


def _field(own: str, name: str, value: object, text: str) -> bool:
    if name in _NUMBERS:
        return all(_measured(own, name, float(one), text) for one in _each_of(value))
    if name == "required":
        return _asked(_NAMES[own], text) is value
    if name == "alt_text":  # "this is recommended" may be of anything about a figure
        named = re.search(_ALT_TEXT, text, re.IGNORECASE) is not None
        return named and _asked(_ALT_TEXT, text) is (value == "required")
    if name == "formats":
        return {_ALSO.get(str(one), str(one)) for one in _each_of(value)} == _taken(text)
    if name == "headings":
        return all(_said(_re(rf"(?<!\w){re.escape(normalise(str(one)))}(?!\w)"), text)
                   for one in _each_of(value))  # fmt: skip
    if (name == "print" and _AT_A_COST.search(text)) or (
        name == "applies_from" and not _RULES.search(text)
    ):
        return False
    if name in _CHOICES:
        return [one for one, way in _CHOICES[name].items() if _said(way, text)] == [value]
    return True  # a width to a height, held to the words as a person's is


def _each_of(value: object) -> Iterable[float]:
    return value if isinstance(value, list) else [value]  # type: ignore[list-item]


def _asked(name: str, text: str) -> bool | None:
    """Whether the words require what `name` finds, or only ask for it; None where they say
    neither, or both."""
    itself = rf"(?:{name})(?!')(?! (?:titles?|captions?|legends?|sources?)\b)"
    asks, requires = (_re(way.replace("NAME", itself)) for way in (_ASKS, _REQUIRES))
    rest = _BUT_NOT_REQUIRED.sub(" ", asks.sub(" ", text))
    no, yes = asks.search(text) is not None, _said(requires, rest)
    return None if yes == no or _AGAINST.search(rest) or (yes and _ONLY.search(text)) else yes


def _taken(text: str) -> set[str]:
    """The kinds of file that the words take."""
    return {name for name, way in _FORMATS.items() for found in _re(way).finditer(text)
            if not _REFUSED.search(text[found.end() :]) and _said(_re(way + r"\Z"),
                                                                  text[: found.end()])}  # fmt: skip


# --------------------------------------------------------------------------------- numbers


def _measured(own: str, name: str, value: float, text: str) -> bool:
    unit, side, axis = _NUMBERS[name]
    if name in _OF and not _OF[name].search(text):
        return False
    there = [one for one in measures(text) if one.unit == unit
             and _of_the_rule(name, one, text) and _of_the_block(own, name, one)]  # fmt: skip
    if side is not None and any(one.side == side for one in there):
        there = [one for one in there if one.side == side]  # "8 to 12 points": not the 12 as well
    return any(one.is_(value) and _on_its_side(name, one, side) and _along(name, one, axis)
               for one in there)  # fmt: skip


def _on_its_side(name: str, one: Measure, side: str | None) -> bool:
    if side is None:  # a width that a figure has, and the widest it may be, which is one too
        return one.side is None or (name == "widths_mm" and one.side == MOST)
    return one.side == side or (one.side is None and name not in _SIDE_NAMED)


def _along(name: str, one: Measure, axis: str | None) -> bool:
    return axis is None or one.axis == axis or (name == "widths_mm" and one.axis is None)


def _of_the_rule(name: str, one: Measure, text: str) -> bool:
    """Whether the number is of what the rule counts, where its unit can be of two things."""
    lead = one.opening if _OF_A_PAIR.match(one.before) else one.before
    beside = f"{lead} {one.after}"
    of_an_item = _ITEM_OF.search(lead) is not None and _ALL.search(beside) is None
    if name in ("items_min", "items_max"):  # "no more than two sentences" of each
        return _SENTENCES.match(one.closing) is None or not (
            of_an_item or _ITEM_OF.search(one.opening) or _ONE_ITEM.search(beside))
    if name == "item_max_words":
        return of_an_item or _EACH.search(beside) is not None
    if name == "max_words":  # "four or five words per label": the four as well
        return not of_an_item and (
            _EACH.search(f"{lead} {re.split('[,:]', one.closing)[0]}") is None)
    if name in ("item_max_chars", "max_file_mb"):
        return _ALL.search(beside) is None
    if name == "min_dpi":
        return _asked_for(one)
    if name in ("min_text_pt", "min_line_pt"):
        own, other = (_LETTERS, _LINES) if name == "min_text_pt" else (_LINES, _LETTERS)
        return _nearest(one, own, other) if other.search(text) else own.search(text) is not None
    return True


def _asked_for(one: Measure) -> bool:
    """Whether a resolution is one the page asks for, by its words or as a line of a list. A
    screen's, a program's own and one that is too low are told of in the same way but for that."""
    if _SCREEN.search(f"{one.opening} {one.after}"):
        return False
    if one.side is not None:
        return True
    sentence = f"{one.opening} {one.closing}"
    if _AGAINST.search(sentence) or _TOO_LOW.search(one.closing):
        return False
    return (_ASKS_FOR.search(one.opening) is not None or _IS_ASKED.search(one.closing) is not None
            or _ITS_LINE.issuperset(re.findall("[a-z]+", sentence.lower())))  # fmt: skip


def _of_the_block(own: str, name: str, one: Measure) -> bool:
    """Whether the number is not of something else that its sentence names: last before it, or with
    an "of" or an "in" after it. "An abstract of 250 words with its highlights" gives these none."""
    other = _ELSEWHERE + _ELSEWHERE_OF.get(name, "")
    if own != ARTWORK:
        other += f"|{_FIGURES.pattern}"
    if re.search(rf"^[^,]*?\b(?:of|in|for) (?:\w+ )?(?:{other})", one.after, re.IGNORECASE):
        return False
    itself = _NAMES[own] + "".join(f"|{way.pattern}" for way in (_OF.get(name),) if way)
    found = [(mark.start(), mark.lastgroup == "own") for mark in re.finditer(
        f"(?P<own>{itself})|(?P<other>{other}|{_THE_PAPER})", _BY_THE_WAY.sub(" ", one.opening),
        re.IGNORECASE)]  # fmt: skip
    return not found or max(found)[1]


def _nearest(one: Measure, own: re.Pattern[str], other: re.Pattern[str]) -> bool:
    """Whether what is named last before the number, or else first after it, is its own."""
    for part, last in ((one.before, True), (one.after, False)):
        marks = sorted([(found.start(), True) for found in own.finditer(part)]
                       + [(found.start(), False) for found in other.finditer(part)])  # fmt: skip
        if marks:
            return marks[-1 if last else 0][1]
    return False


def _resolution(kind: str, value: object, text: str) -> bool:
    """Whether the words give this kind of figure its resolution. They name the kinds before their
    numbers or after them, the same way for each; where they name none it is for all, and "300 and
    1,000 dpi respectively" gives each in its turn."""
    there = [one for one in measures(text) if one.unit == DPI and one.side != MOST
             and _asked_for(one)]  # fmt: skip
    kinds = list(dict.fromkeys(str(one.lastgroup) for one in _KIND.finditer(text)))
    if not kinds or not there:
        return any(one.value == value for one in there)
    if len(there) > 1 and _IN_ORDER.search(text):
        return len(kinds) == len(there) and there[kinds.index(kind)].value == value \
            if kind in kinds else False  # fmt: skip
    first = _KIND.search(there[0].before) is not None
    return any(one.value == value and any(
        found.lastgroup == kind for found in _KIND.finditer(one.before if first else one.after))
        for one in there)  # fmt: skip


__all__ = ["says"]
