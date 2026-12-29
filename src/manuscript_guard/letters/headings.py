"""The lines of a letter that say whose remarks follow, which part of them, or that it ends.

Each reader here is given one line and answers with what it is, or None. A heading may be the
whole line, or its start: "Reviewer #1: The authors report" is a heading and the first words of
a remark, and `end` is where the remark begins.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, replace

from manuscript_guard.letters import words

#: How much of a line is looked at: a heading, or a label, stands in its first characters.
LOOKED_AT = 200
#: The most words a heading has.
_MOST = 18
#: The most characters that brackets in a heading hold.
_BRACKETS = 90

_DECORATED = re.compile(r"[\s>*_=~|•·-]*(?:#{1,6}(?=[\s*_])[\s*_]*)?")
_TOKEN = re.compile(r"\(s\)|['’]s?(?![^\W\d_])|[^\W\d_]+|[0-9]+(?:st|nd|rd|th)?|\S", re.IGNORECASE)
_RULE = re.compile(r"[\s>]*([*_=~#.·•-])(?:\s*\1){2,}\s*")
_PAGE = re.compile(
    r"[\s\-–—]*(?:(?:page|seite|página|pagina|стр\.?|p\.)\s*[0-9]{1,3}"
    r"(?:\s*(?:of|/|de|von|sur|di|из)\s*[0-9]{1,3})?|[0-9]{1,3}\s*(?:of|/|von|sur|из)\s*[0-9]{1,3}"
    r"|[0-9]{1,3}\s*(?:ページ|页|頁|쪽))[\s\-–—]*",
    re.IGNORECASE,
)
_NUMBERED = re.compile(r"\s*\(?(?:[0-9]{1,2}|[A-Za-z]|[IVXivx]{1,4})[.):]\s+")

WHO, PART, REMARKS = "who", "part", "remarks"


@dataclass(frozen=True)
class Heading:
    """What a line, or its start as far as `end`, is the heading of. `kind` is `WHO` for a
    reviewer or an editor, `PART` for a part of their remarks, and `REMARKS` where it names
    neither: "Comments to the Author"."""

    kind: str
    named: str
    end: int
    #: A reviewer's id, or what the id of a point in a part says.
    id: str = ""
    #: What a point's id starts with: "2" for Reviewer 2, "E" for the editor.
    prefix: str = ""
    editor: bool = False
    #: The line holds the title and nothing more, no "comments" and no colon: a signature may.
    bare: bool = False
    #: It ends as a sentence does: "Reviewer 1."
    stopped: bool = False
    #: Words of a remark follow it on its line.
    inline: bool = False


def folded(line: str) -> str:
    """The start of `line`, each full-width letter, digit and mark as the plain one, at the
    same places. A numeral in a circle is left: it is a label by itself."""
    start = line[:LOOKED_AT]
    if start.isascii():
        return start
    out = []
    for char in start:
        plain = char if char in words.CJK_DIGITS else unicodedata.normalize("NFKC", char)
        out.append(plain if len(plain) == 1 else char)
    return "".join(out)


def blank(line: str) -> bool:
    """Whether `line` holds no words, asked without a copy of it: a line may be the letter."""
    return not line or line.isspace()


def lower(text: str) -> bool:
    """Whether the first letter of `text` is a small one."""
    return next((char.islower() for char in text[:40] if char.isalpha()), False)


def is_rule(line: str) -> bool:
    """Whether `line` is drawn to part what is above it from what is below."""
    return len(line) <= 1000 and _RULE.fullmatch(line) is not None


def is_page(line: str) -> bool:
    """Whether `line` is a page's number, printed between two of its lines."""
    return len(line) <= 60 and _PAGE.fullmatch(folded(line)) is not None


def is_closing(line: str) -> bool:
    said = " ".join(folded(line).casefold().split()).strip(" ,.!;:*_、。")
    return said in words.CLOSING or said.startswith(words.CLOSING_STARTS)


def is_greeting(line: str) -> bool:
    return len(line.strip()) <= 120 and words.GREETING.match(line) is not None


def heading_of(line: str, *, starts: bool = True) -> Heading | None:
    """The heading `line` is, or begins with. `starts` says that a paragraph starts at it, so
    that "Reviewer 1. The dose" may be a name and a remark."""
    said = folded(line)
    at = _DECORATED.match(said).end()  # type: ignore[union-attr]
    if at == len(said):
        return None
    return _cjk(line, said, at) or _named(line, said, at, starts) or _part(line, said, at)


# ----------------------------------------------------------------------- read word by word


@dataclass(frozen=True)
class _Word:
    said: str
    start: int
    end: int


def _words(said: str, at: int) -> list[_Word]:
    found = []
    for token in _TOKEN.finditer(said, at):
        found.append(_Word(token.group().casefold(), token.start(), token.end()))
        if len(found) > _MOST:
            break
    return found


def _after(line: str, end: int) -> tuple[int, bool]:
    """Where the remark on a heading's own line begins, and whether there is one."""
    rest = line[end:]
    begins = end + len(rest) - len(rest.lstrip(" \t*_\N{IDEOGRAPHIC SPACE}"))
    return (len(line), False) if blank(line[begins:]) else (begins, True)


def _finish(line: str, found: list[_Word], at: int, starts: bool) -> tuple[int, bool, bool] | None:
    """Where a heading whose words end before word `at` ends, whether a remark follows on its
    line, and whether it ends as a sentence does; None where what follows is no heading's end."""
    if at < len(found) and found[at].said == "(":
        shut = line.find(")", found[at].end, found[at].end + _BRACKETS)
        shut = shut if shut >= 0 else line.find("\N{FULLWIDTH RIGHT PARENTHESIS}", found[at].end)
        if shut < 0:
            return None
        at = next((n for n, word in enumerate(found) if word.start > shut), len(found))
        if at == len(found) and line[shut + 1 : shut + 60].strip(" *_:.=~#-–—\n\t"):
            return None  # what follows was not among the words read
    if at == len(found):
        return len(line), False, False
    if not line[found[at].start :].strip(" \t\n*_=~#-–—"):
        return len(line), False, False
    mark, end = found[at].said, found[at].end
    begins, more = _after(line, end)
    if mark == ":":
        return begins, more, False
    if mark in "-–—|" and (not more or line[found[at].start - 1].isspace()):
        return begins, more, False
    if mark == "." and (not more or (starts and line[begins].isupper())):
        return begins, more, not more
    return None


def _number(found: list[_Word], at: int) -> tuple[str, int] | None:
    """The number of a reviewer that starts at word `at`, as the id writes it, and the word
    after it. A colon may stand before it where nothing but the number follows."""
    past = at
    while past < len(found) and (found[past].said in words.SIGN or found[past].said in ":.*_"):
        past += 1
    if past == len(found):
        return None
    said = found[past].said
    if said in words.CJK_DIGITS:
        number = str(words.CJK_DIGITS[said])
    elif said.isdigit() and len(said) <= 2:
        # A sign such as one in a double circle is a digit too, and no number to `int`.
        number = str(int("".join(str(unicodedata.digit(one)) for one in said)))
    elif said in words.NUMBER:
        number = str(words.NUMBER[said])
    elif re.fullmatch(r"[ivx]{1,4}", said) and words.roman(said):
        number = str(words.roman(said))
    elif re.fullmatch(r"[a-h]", said):
        number = said
    else:
        return None
    if ":" in {word.said for word in found[at:past]} and past + 1 < len(found) and (
        found[past + 1].said not in "*_-–—(" and not found[past + 1].said.isalpha()
    ):  # fmt: skip
        return None  # "Reviewer: 1. The dose" is a remark's number
    if past + 1 < len(found) and found[past + 1].said in ".-/" and past + 2 < len(found) and (
        found[past + 2].said[0].isdigit() and found[past + 2].start == found[past + 1].end
    ):  # fmt: skip
        return None  # "Reviewer 1.3" numbers a remark
    return number, past + 1


def _plain(found: list[_Word], at: int) -> int:
    """The first word from `at` on that says more than whose remarks these are, or to whom."""
    while at < len(found) and (
        found[at].said in words.COMMENT or found[at].said in words.REPORT
        or found[at].said in words.LINK or found[at].said in words.AUTHOR
        or found[at].said[0] in "'’" or found[at].said == "(s)"
    ):  # fmt: skip
        at += 1
    return at


def _named(line: str, said: str, at: int, starts: bool) -> Heading | None:
    """A heading that names a reviewer or an editor, or says that remarks follow."""
    found = _words(said, at)
    kinds: list[str] = []
    ordinal = 0
    past = 0
    while past < len(found):
        word = found[past].said
        if word in words.REVIEWER or word in words.EDITOR:
            break
        if word in words.REVIEW and (number := _number(found, past + 1)):
            return _reviewer(line, found, past, "reviewer", "", number, starts)
        if word in words.EDITOR_KIND or word in words.QUALIFIED:
            kinds.append(word)
        elif word in words.ORDINAL:
            ordinal = words.ORDINAL[word]
        elif not (word in words.PLAIN or _plain(found, past) > past):
            break
        past += 1
    if past < len(found) and found[past].said in words.REVIEWER:
        kind = words.REVIEWER[found[past].said]
        qualified = next((words.QUALIFIED[one] for one in kinds if one in words.QUALIFIED), "")
        number = (str(ordinal), past + 1) if ordinal else _number(found, past + 1)
        if number or qualified:
            return _reviewer(line, found, past, kind, qualified, number, starts)
    elif past < len(found) and found[past].said in words.EDITOR and not ordinal:
        heading = _editor(line, found, past, kinds, starts)
        if heading:
            return heading
    return _remarks(line, found, starts)


def _reviewer(line: str, found: list[_Word], at: int, kind: str, qualified: str,
              number: tuple[str, int] | None, starts: bool) -> Heading | None:  # fmt: skip
    said, past = number or ("", at + 1)
    ended = _finish(line, found, _plain(found, past), starts)
    if ended is None:
        return None
    first = at
    while first and (found[first - 1].said in words.ORDINAL or found[first - 1].said
                     in words.QUALIFIED):  # fmt: skip
        first -= 1
    named = line[found[first].start : found[past - 1].end].strip()
    base = f"{qualified}-{kind}" if qualified else kind
    prefix = "".join(part[0] for part in base.split("-")).upper() if qualified else ""
    end, inline, stopped = ended
    return Heading(WHO, named, end, f"{base}-{said}" if said else base,
                   prefix + said.upper(), stopped=stopped, inline=inline)  # fmt: skip


def _editor(line: str, found: list[_Word], at: int, kinds: list[str],
            starts: bool) -> Heading | None:  # fmt: skip
    past, chief = at + 1, []
    tail = [word.said for word in found[past : past + 4]]
    if tail[:4] == ["-", "in", "-", "chief"]:
        past, chief = past + 4, ["in", "chief"]
    elif tail[:2] in (["in", "chief"], ["en", "chef"]):
        past, chief = past + 2, ["in", "chief"]
    said = None
    if past < len(found) and found[past].said.isdigit():
        said = _number(found, past)
    number, past = said or ("", past)
    rest = _plain(found, past)
    ended = _finish(line, found, rest, starts)
    if ended is None:
        return None
    end, inline, stopped = ended
    parts = [*kinds, "editor", *chief]
    first = at - len(kinds) if kinds and found[at - 1].said in words.EDITOR_KIND else at
    named = line[found[first].start : found[past - 1].end].strip()
    prefix = "".join(part[0] for part in parts).upper()
    if _written_to(found[:rest], at):
        return Heading(REMARKS, line[found[0].start : found[past - 1].end], end, inline=inline)
    said_more = any(word.said in words.COMMENT | words.REPORT for word in found[:rest])
    bare = not said_more and rest == len(found)
    return Heading(WHO, named, end, "-".join([*parts, number] if number else parts),
                   prefix + number, editor=True, bare=bare, stopped=stopped,
                   inline=inline)  # fmt: skip


def _written_to(found: list[_Word], at: int) -> bool:
    """Whether the editor named at word `at` of a heading's words is one the remarks are written
    to, "Comments to the authors and the editor", and not who writes them: "Comments from an
    editor", "Comments to the Author Associate Editor"."""
    joined = False
    for n in range(at - 1, -1, -1):
        said = found[n].said
        if said in words.FROM or (said in words.AUTHOR and not joined):
            return False
        joined = joined or said in words.AND
        if said in words.TO:
            return found[n - 1].said not in words.FROM if n else not _english(found, at)
    return False


def _english(found: list[_Word], at: int) -> bool:
    """Whether a heading that opens on "an", which is German for "to", is English: "An Associate
    Editor's comments", with an English editor at word `at` and what that one wrote after it."""
    return (
        found[0].said in words.TO_OR_ENGLISH
        and found[at].said in ("editor", "editors")
        and all(word.said in words.EDITOR_KIND for word in found[1:at])
        and any(word.said in words.COMMENT | words.REPORT for word in found[at + 1 :])
    )


def _remarks(line: str, found: list[_Word], starts: bool) -> Heading | None:
    """"Comments to the Author", "Reviewers' comments:", which name nobody in particular, or
    "Editorial comments:", whose are the editor's."""
    at, strong, named = 0, False, False
    while at < len(found):
        word = found[at].said
        strong = strong or word in words.COMMENT
        if word in words.REVIEWERS or word in words.REVIEWER or word in words.AUTHOR:
            named = True
        elif not (word in words.EDITORS or word in words.EDITOR or word in words.OFFICE
                  or word in words.PLAIN or word in words.AND
                  or _plain(found, at) > at):  # fmt: skip
            break
        at += 1
    reported = any(word.said in words.REPORT for word in found[:at])
    alone = at == 1 and named and found[0].said not in words.AUTHOR  # "Reviewers:"
    if not at or not (strong or (named and reported) or alone):
        return None
    ended = _finish(line, found, at, False)
    if ended is None or ended[2] or (alone and at == len(found)):
        return None
    end, inline, _stopped = ended
    if (writer := _in_brackets(line, found, at)) is not None:
        return replace(writer, end=end, bare=False, inline=inline)
    named_as, who = line[found[0].start : found[at - 1].end], [word.said for word in found[:at]]
    editor = next((n for n, word in enumerate(who) if word in words.EDITORS or word in words.EDITOR
                   or word in words.OFFICE), None)  # fmt: skip
    if editor is not None and not _written_to(found[:at], editor) and not any(
        word in words.REVIEWERS or word in words.REVIEWER for word in who
    ):  # fmt: skip
        return Heading(WHO, named_as, end, "editor", "E", editor=True, inline=inline)
    return Heading(REMARKS, named_as, end, inline=inline)


def _in_brackets(line: str, found: list[_Word], at: int) -> Heading | None:
    """Who writes the remarks, where the brackets at word `at`, after a heading that names
    nobody, say it: "Comments to the Authors (Editor):"."""
    if at == len(found) or found[at].said != "(":
        return None
    inside = folded(line[found[at].end :][:_BRACKETS]).partition(")")[0]
    writer = heading_of(inside)
    return writer if writer is not None and writer.kind == WHO and not writer.inline else None


def _part(line: str, said: str, at: int) -> Heading | None:
    """"Major comments", "Minor:", "A. Specific remarks": a part of one reviewer's remarks."""
    numbered = _NUMBERED.match(said, at)
    for begins in (at, numbered.end()) if numbered else (at,):
        found = _words(said, begins)
        past, kind = 0, ""
        while past < len(found):
            word = found[past].said
            if word in words.SECTION or word in words.ALONE:
                kind = kind or words.SECTION.get(word) or words.ALONE[word]
            elif not (word in words.SECTION_NOUN or _plain(found, past) > past):
                break
            past += 1
        if not kind or (past == 1 and found[0].said not in words.SOLO
                        and found[0].said not in words.ALONE):  # fmt: skip
            continue
        ended = _finish(line, found, past, False)
        if ended and not ended[2] and not (ended[1] and begins != at):
            return Heading(PART, line[found[0].start : found[past - 1].end], ended[0], kind,
                           inline=ended[1])  # fmt: skip
    return None


# ------------------------------------------------------------ Japanese, Chinese and Korean


def _cjk(line: str, said: str, at: int) -> Heading | None:
    if said.isascii():
        return None
    shown = said.rstrip(" \t\n*_=~#-")
    for pattern, read in ((words.CJK_REVIEWER, _cjk_reviewer), (words.CJK_EDITOR, _cjk_editor)):
        found = pattern.match(shown, at)
        if found and (heading := read(line, found)):
            return heading
    for kind, pattern in words.CJK_SECTION:
        found = pattern.match(shown, at)
        if found:
            end, inline = _after(line, found.end("end")) if found["end"] else (len(line), False)
            return Heading(PART, found["who"], end, kind, inline=inline)
    found = words.CJK_GENERAL.match(shown, at)
    if found is None:
        return None
    end, inline = _after(line, found.end("end")) if found["end"] else (len(line), False)
    return Heading(REMARKS, found.group().rstrip(": "), end, inline=inline)


def _cjk_reviewer(line: str, found: re.Match[str]) -> Heading | None:
    end, inline = _after(line, found.end("end")) if found["end"] else (len(line), False)
    named = line[found.start("who") : found.end("who")].strip()
    said = found["after"] or found["before"]
    if said is None:
        return Heading(REMARKS, named, end, inline=inline)
    number = said.casefold() if said.isalpha() and said.isascii() else str(words.cjk_number(said))
    return Heading(WHO, named, end, f"reviewer-{number}", number.upper(), inline=inline)


def _cjk_editor(line: str, found: re.Match[str]) -> Heading | None:
    end, inline = _after(line, found.end("end")) if found["end"] else (len(line), False)
    named = found["who"]
    bare = found.group().strip() == named
    return Heading(WHO, named, end, "editor", "E", editor=True, bare=bare, inline=inline)
