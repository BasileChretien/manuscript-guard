"""The passwords typed in a script with their name beside them, which `sent.keys` does not know:
taken out of code before it goes to a model's provider.

`sent.keys` reads for the findings too, where each false alarm is an author's time, so it asks much
of a value before it calls one a password. Here it is the other way round: what is taken out by
mistake costs a line of a script, and what is left in has been sent. The ways to write a password do
not end (rounds 1 to 4 of #1315), so after a name that is a password's and nothing else, **what
stands there goes, to the end of the line**, but for two things.

- What is plainly no password stays: nothing, `NULL`, a variable called as one (`args.password`),
  and a call that asks for it (`Sys.getenv("PW")`, `getpass()`). A default given with it,
  `os.getenv("PW") or "..."`, is no such thing.
- A value whole in its quotes, with no quote of its kind in it, goes alone: the query of a cohort
  may stand after it.

**Where a value is typed, no variable stands** but one marked as such, `&dbpw`, `$pw`, or `{pw}` in
a text that is filled: in a text, `"uid=ada;pwd=..."`, after SAS's `%let`, `libname` and
`connect to`, in Stata's option and macro, after a shell's option and a notebook's `%env`.
`LabPass1` ends as the name of a password does. Where a text has `pwd=%s`, what fills it goes.

`pw`, `pass` and `token` are other things as often: a survey's weight, an exam passed, a word of a
text. After those a value goes where it is typed, where it is in quotes, and where it mixes letters
and digits as a password does. The rest is what has no name before it: an address, a request's
header, `"..." -> password`.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from collections.abc import Iterator
from functools import partial
from operator import itemgetter
from typing import NamedTuple

from manuscript_guard.sent.keys import WITHHELD

#: How long what a pattern looks beyond may be: a script can have a table of 400,000 characters on
#: one line, and a pattern that looked to its end from each of its letters would take hours.
_LONG = 500
#: `secret` alone comes after `secret.key`, which it would end at the dot.
_SURE = (r"(?:pwd|passw(?:or)?[dt]|passphrase|mot[ _-]?de[ _-]?passe|kennwort|contrase[nñ]a"
         r"|(?:api|access|account|auth|secret|private)[_.-]?key|secret"
         r"|(?:auth|access|api|bearer|redcap|refresh)[_-]?token)s?")  # fmt: skip
#: What is called so and may be something else. `bypass` is an operation.
_UNSURE = r"(?<!by)(?<!com)pass|pw"
_NAME = re.compile(rf"(?<![\w-])[\w-]{{0,40}}?(?:(?P<sure>{_SURE})|(?P<unsure>{_UNSURE})"
                   r"|token|authorization)\d{0,2}(?![\w-])", re.IGNORECASE)  # fmt: skip
#: What gives a value to the name before it: `<-`, `=`, `:`; the next of a call's texts,
#: `"password", "..."`, where that is no option, `"-p"`; a text after a space, as SQL and Stata
#: write.
_GIVES = re.compile(
    r"(?:\\?[\"'`]|\]){0,3}[ \t]{0,40}(?:<<?-|:=|=>|=(?![=~])|:(?![:=]))"
    r"|[\"'][ \t]{0,40},[ \t]{0,40}(?=[rbu]{0,2}[\"'](?!-)|\Z)|[ \t]{1,40}(?=[\"'][^\s\"'+,)])",
    re.IGNORECASE)  # fmt: skip
#: `pw: str = "..."`, whose value is after the `=`. No type has a digit: a key ends in `=` too.
_ANNOTATED = re.compile(
    r"[ \t]{0,40}:[ \t]{0,40}[A-Za-z_.]{1,60}(?:\[[A-Za-z_., |]{0,60}\])?"
    r"(?:[ \t]{0,9}\|[ \t]{0,9}[A-Za-z_.]{1,60}){0,4}[ \t]{0,40}=(?!=)")
#: After a shell's option, `--password ...`, and after the name in a notebook's `%env PASSWORD ...`.
_SHELL = re.compile(r"[ \t]{1,40}(?=[^\s|&;<>-])")
_ENV = re.compile(r"%(?:set_)?env[ \t]{1,40}\Z")
#: Stata's option, `password(...)`, and its macros, `global password ...`.
_OPTION = re.compile(r"(?i)(?:pwd|passw(?:or)?d|pass|pw)\Z")
_MACRO = re.compile(r"(?i)(?:^|[;{])[ \t]*(?:qui\w*[ \t]+)?(?:loc\w*|gl\w*|sca\w*)[ \t]+\Z")
#: A value that is still to come, on the next line. After `if not password:` none is.
_TO_COME = re.compile(r"[ \t]*(?:\\|///.*|\.\.\.)?\Z", re.DOTALL)
_BLOCK = re.compile(r"[ \t]*(?:if|elif|else|while|for|with|case|def|class|except)\b.*:[ \t]*\Z")
#: A value that goes on at the next line, whatever has been taken of it: `paste0(`, a text of many
#: lines, `"..." +`.
_GOES_ON = re.compile(r"(?:[(\[{+&\\]|\"{3}|'{3})[ \t]*\Z")
#: What is given where a password is not, on the next line: `args$pw %||%`.
_OR_NEXT = re.compile(r"(?:%?\|\|%?|\belse)[ \t]*\Z")

#: A statement of SAS, after which a value is typed as it is.
_COMMAND = re.compile(r"%let\b|\blibname\b|\bconnect(?:ion)?[ \t]{1,9}to\b", re.IGNORECASE)

_CALLED = rf"[\w-]{{0,40}}?(?:{_SURE}|pass|pw|token)\d{{0,2}}"
#: As a variable is. One with a digit in it, `LabPass1`, is a password as well as a name.
_NO_DIGIT = rf"(?:[^\W\d]|-){{0,40}}?(?:{_SURE}|pass|pw|token)"
_OF = r"(?:\w{1,40}(?:\.|::?:?|\$)){0,4}"
_ASKS = (r"(?:getenv|environ(?:\.get)?|env|getwd|getcwd|get_?pass|key_get|ask\w{0,20}|readline"
         r"|input|read_?lines|symget|get_?secret)")  # fmt: skip
_S = r"[ \t]{0,40}"
_TEXT = rf"(?:\w{{1,40}}{_S}={_S})?(?:[\"'][^\"'()]{{0,120}}[\"']|[\w.]{{0,60}})"
_AT_END = r"|\|>|%>%|for\b|if\b|\Z))"
#: What ends a value in code, and a variable: a text over several lines has `Pwd=...;` on one.
_ENDS, _ENDS_NAME = rf"(?={_S}(?:[,;)\]}}#\0]{_AT_END}", rf"(?={_S}(?:[,)\]}}#\0]{_AT_END}"
_ENDS_TYPED = rf"(?={_S}(?:[,;)\]}}#\"'\0]{_AT_END}"
_MARKED = (rf"&{{1,2}}\w{{1,40}}\.?{_ENDS_TYPED}|`\w{{1,40}}'{_ENDS_TYPED}"
           rf"|\$\{{?[A-Za-z_]\w{{0,40}}\}}?{_ENDS_TYPED}")  # fmt: skip


def _none(variable: str) -> re.Pattern[str]:
    """What stands in a password's place in code and is none, a `variable` among it."""
    return re.compile(
        r"(?:[\"']?\0[\"']?"  # `sent.keys` has taken it out.
        r"|(?=[,;)\]}])"  # Nothing is given.
        rf"|(?:none|null|na|true|false|t|f|missing|str|string|bytes|character|optional\[\w+\]){_ENDS}"
        rf"|{_MARKED}|(?:[\w.$@:]{{0,80}}[.$@:])?{variable}"
        rf"|[\w.$]{{1,80}}\[{{1,2}}[\"']{_CALLED}[\"']\]{{1,2}}{_ENDS}"
        rf"|{_OF}(?:{_ASKS}(?:\({_S}{_TEXT}{_S}\)|\[{_TEXT}\])"
        rf"|(?:key_get|get_password)\({_S}{_TEXT}{_S},{_S}{_TEXT}{_S}\))"
        rf"(?:\[\d\]|\.\w{{1,20}}\(\)){{0,3}}{_ENDS})", re.IGNORECASE)  # fmt: skip


_NONE = _none(rf"(?:{_NO_DIGIT}|key){_ENDS_NAME}")
#: The same after a text has ended, where only code stands: `"pwd=" || pw2;`.
_NONE_AFTER = _none(rf"(?:{_CALLED}|key){_ENDS}")
#: The same where a value is typed: a variable is marked, and `%s` is filled.
_NONE_TYPED = re.compile(rf"[\"']?\0[\"']?|(?=[,;)\]}}])|{_MARKED}|%[sdfgi]{_ENDS_TYPED}")
#: A shell's variable, or a notebook's, whatever follows it: `--password $PW --db x`.
_NONE_SHELL = re.compile(r"[\"']?(?:\$\{?[A-Za-z_]\w{0,40}\}?|\{[\w.]{1,40}\})[\"']?(?=[\s\"']|\Z)")
#: What is filled by what stands after its text.
_FILLED = re.compile(r"\\?[\"']?%s")
_BRACED = re.compile(rf"\{{{{1,3}}{_S}(?:[\w.$]{{0,80}}[.$])?{_CALLED}{_S}\}}{{1,3}}{_ENDS_TYPED}",
                     re.IGNORECASE)  # fmt: skip
#: What fills the `{pw}` of a text beside it.
_FILLS = re.compile(r"glue|\.format\b|str_interp", re.IGNORECASE)
#: A count, or a share, after `pass` and `pw`: no password is as short.
_A_COUNT = re.compile(r"(?=[\d.])\d{0,2}(?:\.\d{1,3})?(?=[\s,;)\]}\"'&]|\Z)")
#: A call that asks for a password, with more in it than its name: a default, for one.
_ASKED = re.compile(rf"{_OF}{_ASKS}[(\[]", re.IGNORECASE)
#: What is given where a password is not: `or "..."`, and `default="..."` in a call.
_A_VALUE = rf"[( \t]{{0,9}}[rbuf]{{0,2}}([\"'])(?P<value>(?:(?!\1).){{1,{_LONG}}})\1"
_OR_ELSE = re.compile(rf"(?:\b(?:or|else)\b|\|\||\?[?:]|%\|\|%){_A_VALUE}", re.IGNORECASE)
_DEFAULT = re.compile(r"(?:\bor\b|\|\||\?[?:]|%\|\|%|\b(?:unset|default|fallback"
                      rf"|if_?(?:unset|missing|none|null))[ \t]{{0,9}}=){_A_VALUE}", re.IGNORECASE)
#: Nothing is given, and the text it would stand in ends.
_CLOSES = re.compile(rf"[\"']{_S}(?:[;)\]}}]|\Z)")
#: From one text to the next in which the value is: `"pwd=", pw`, `"Bearer " + "..."`.
_NEXT = re.compile(rf"[\"']{_S}(?:[,+&.]|\|\|){_S}")
#: A value whole in its quotes.
_QUOTED = re.compile(r"[rbuf]{0,2}([\"'])(?P<value>(?:(?!\1)[^\\])*)\1"
                     rf"(?={_S}(?:[,;)\]}}:#]|\|>|%>%|\Z))", re.IGNORECASE | re.DOTALL)
#: Letters and digits mixed, which no word, no number and no `perwt2010` is: a letter after a digit,
#: or both cases of letters and a digit.
_MIX = (r"(?=[^\s;(]{6})(?:(?=[^\s;(]{0,60}\d[^\s;(\d]{0,60}[A-Za-z])|(?=[^\s;(,)]{6})"
        r"(?=[^\s;(,)]{0,60}[a-z])(?=[^\s;(,)]{0,60}[A-Z])(?=[^\s;(,)]{0,60}\d))")  # fmt: skip
_MIXED = re.compile(rf"(?P<value>{_MIX})")
_MIXED_OR_QUOTED = re.compile(rf"(?P<value>\\?[\"']|{_MIX})")
_ANY = re.compile(r"(?P<value>)")
_SPACES = re.compile(r"[ \t]*")
_A_TEXT = re.compile(r"[ \t]*[rbuf]{0,2}[\"']", re.IGNORECASE)
#: What no words hold, nor the name of a setting, `OSF_TOKEN`: a digit, or a capital after a letter
#: that is none.
_NO_WORDS = re.compile(r"\d|[a-z][A-Z]")

#: An address: its user's name may be an e-mail address, and its password hold a quote.
_ADDRESS = re.compile(r"://[^\s/:\"']{0,200}:(?P<value>\S{1,200})@")
_PARAMETER = re.compile(rf"[?&](?:{_CALLED}|key|sig|signature)=(?!\{{)(?P<value>[^&\"'\s#;]+)",
                        re.IGNORECASE)  # fmt: skip
_HEADER = re.compile(r"\b(?:Bearer|Basic|Token)(?:[ \t]+|[ \t]*(?:%s)?[\"'][ \t]*(?:[,+&.]|\|\|)"
                     r"[ \t]*[rbuf]{0,2}[\"'])(?P<value>[\w.~+/=|-]{12,})", re.IGNORECASE)
_KEY_CALL = re.compile(r"(?:api|access)_?key\([ \t]*[\"'](?P<value>[^\"']{12,500})[\"']", re.I)
#: The second of two texts given together: `auth=("ada", "...")`, `authenticate("ada", "...")`.
_PAIR = re.compile(
    r"(?:auth(?!ors?\b)|cred|login)\w{0,20}[ \t]{0,9}(?:(?:=|<-|:)[ \t]{0,9}[\w.]{0,40})?[(\[]"
    r"[ \t]{0,9}(?:\w{1,20}[ \t]{0,9}=[ \t]{0,9})?[\"'][^\"']{0,100}[\"'][ \t]{0,9},[ \t]{0,9}"
    r"(?:\w{1,20}[ \t]{0,9}=[ \t]{0,9})?[\"'](?P<value>[^\"']{1,200})[\"']", re.IGNORECASE)
_ASSIGNED_RIGHT = re.compile(rf"(?P<value>[\"'][^\"']{{1,{_LONG}}}[\"']){_S}->>?{_S}"
                             rf"{_CALLED}\b", re.IGNORECASE)  # fmt: skip
#: Several names given at once, one of them a password's: `user, password = "ada", "..."`.
_SEVERAL = re.compile(rf"[ \t(]{{0,40}}(?=[\w. \t,]{{0,200}}(?<!\w){_CALLED}[ \t]{{0,9}}[,)=])"
                      r"(?:[\w.]{1,60}[ \t]{0,9},[ \t]{0,9}){1,5}[\w.]{1,60}[ \t)]{0,9}=(?!=)",
                      re.IGNORECASE)  # fmt: skip
#: What a line with any of these holds.
_WORTH = re.compile(r"(?i)pwd|pass|pw|kennwort|contrase|secret|token|key|bearer|basic|auth|cred"
                    r"|login|sig|://")  # fmt: skip
#: What stands for a key already taken out while a line is read.
_OUT = "\0"

#: A text in its quotes, to the line's end where it is not closed. An apostrophe after a letter
#: opens none, `don't` and Stata's `` `pw' ``, nor does the mark of R's documentation, `#'`.
#: What is no quote and no backslash is taken as one run: `re` keeps a place to go back to for each
#: turn of a repeat, 380 MB for a line of a million characters taken one by one.
_TEXTS = re.compile(
    r"\A[ \t]*#'|(?:(?<!\w)(?P<how>[rbuf]{0,2})(?=[\"'])|(?=\"))"
    r"(?P<quote>\"{3}|'{3}|\"|')(?P<text>(?:[^\\\"'\n]+|\\.|(?!(?P=quote)).)*)(?:(?P=quote))?",
    re.IGNORECASE)
_BRACKETS = re.compile(r"[()\[\]{}]")
#: How many lines of a call are read for the default of the password it asks for.
_LINES = 20


class _Line(NamedTuple):
    """A line of code, and what is read of it once: its texts, as where each starts and ends and
    whether the text itself is one that is filled, whether something on the line fills one, and
    where a statement of SAS begins."""

    line: str
    texts: list[tuple[int, int, bool]]
    fills: bool
    command: int

    def text_at(self, at: int) -> tuple[int, int, bool] | None:
        """The text that a value starting at `at` is in."""
        before = bisect_right(self.texts, at, key=itemgetter(0)) - 1
        return self.texts[before] if before >= 0 and at <= self.texts[before][1] else None

    def depths(self, start: int = 0, depth: int = 0) -> Iterator[tuple[int, int]]:
        """Where each bracket of the code after `start` stands, with how many are open past it."""
        for bracket in _BRACKETS.finditer(self.line, start):
            if not self.text_at(bracket.start()):
                depth += 1 if bracket[0] in "([{" else -1
                yield bracket.start(), depth


class _Call(NamedTuple):
    """A call that goes on at the next line: how many brackets are open, for how many lines more it
    is read, and whether every text in it goes or only what is given as a default."""

    depth: int
    lines: int
    every: bool


def _read(line: str) -> _Line:
    command = _COMMAND.search(line)
    texts = [(*one.span("text"), "f" in (one["how"] or "").lower())
             for one in _TEXTS.finditer(line) if one["quote"]]  # fmt: skip
    fills = _FILLS.search(line) is not None
    return _Line(line, texts, fills, command.end() if command else len(line))


def without_passwords(code: str) -> str:
    """`code`, whose keys `sent.keys` has taken out, without these either."""
    out: list[str] = []
    waits: re.Pattern[str] | None = None  # What a value that is still to come starts with.
    call: _Call | None = None
    for line in code.replace(WITHHELD, _OUT).split("\n"):
        spans, start = [], 0
        if call:
            call = _in_the_call(_read(line), call, spans)
        if waits and line.strip():
            first = _SPACES.match(line).end()
            start = _value(line, first, spans, _How(sure=True)) if waits.match(line, first) else 0
            waits = _open(line, spans)
        if start < len(line) and _WORTH.search(line):
            waits, opened = _named(_read(line), start, spans)
            call = opened or call
        if _WORTH.search(line):
            spans += _unnamed(line)
        out.append(_without(line, spans))
    return "\n".join(out).replace(_OUT, WITHHELD)


def _in_the_call(read: _Line, call: _Call, spans: list[tuple[int, int]]) -> _Call | None:
    """Put what the call gives on this line into `spans`, and say whether it goes on."""
    depth, end = call.depth, len(read.line)
    for at, depth in read.depths(depth=call.depth):
        if depth <= 0:
            end = at
            break
    found = ([(start, stop) for start, stop, _filled in read.texts if stop > start] if call.every
             else [one.span("value") for one in _DEFAULT.finditer(read.line)])  # fmt: skip
    spans += [one for one in found if one[0] < end]
    goes_on = depth > 0 and call.lines > 1
    return call._replace(depth=depth, lines=call.lines - 1) if goes_on else None


class _How(NamedTuple):
    """How the value after a name is read: `sure` where the name is a password's and nothing else,
    `worded` where it is often a word's, `typed` where no variable stands but one that is marked,
    `filled` where `{pw}` is one, `shell` after a shell's option."""

    sure: bool = False
    worded: bool = False
    typed: bool = False
    filled: bool = False
    shell: bool = False


def _named(
    read: _Line, start: int, spans: list[tuple[int, int]]
) -> tuple[re.Pattern[str] | None, _Call | None]:
    """Put what follows each password's name into `spans`. Where the last one's value is still to
    come, on the next line, what it starts with, and the call that goes on there."""
    line, waits, call = read.line, None, None
    # From where a default is one, after a value and after a name, and from where a text is filled.
    given = asked = filled = len(line)
    while name := _NAME.search(line, start):
        start, sure = name.end(), name["sure"] is not None
        if (gives := _given(read, name)) is None:
            if line[start : start + 1] in ("'", '"'):
                asked, call = min(asked, start), partial(_argument, read, start)
            continue
        if _TO_COME.match(line, gives):
            listed = "," in line[start:gives]
            call = partial(_argument, read, start) if listed else None
            if sure and not _BLOCK.match(line):
                waits = _A_TEXT if listed else _ANY
            break
        first = _SPACES.match(line, gives).end()
        if (text := read.text_at(first)) and _FILLED.match(line, first):
            filled = min(filled, text[1])
        listed = "," in line[name.end() : gives]
        how = _how(read, name, gives, sure)
        start = _value(line, first, spans, how)
        whole = start == len(line) and bool(spans) and spans[-1][1] == start
        given, asked = min(given, first), min(asked, gives) if listed else asked
        call = (None if how.shell else partial(_argument, read, gives) if listed and not whole
                else partial(_goes_on, read, first, every=whole))  # fmt: skip
    if filled < len(line):
        call = partial(_filled_by, read, filled, spans)
    elif several := _SEVERAL.match(line):
        call = partial(_given_at_once, read, several.end(), spans)
    spans += [one.span("value") for one in _OR_ELSE.finditer(line, given)]
    spans += [one.span("value") for one in _DEFAULT.finditer(line, asked)]
    goes_on = call() if call else None
    spans.sort()
    if not waits and given < len(line) and _OR_NEXT.search(line, max(given, len(line) - 40)):
        waits = _A_TEXT
    return waits or _open(line, spans), goes_on


def _how(read: _Line, name: re.Match[str], gives: int, sure: bool) -> _How:
    """How the value that `name` is given at `gives` is read."""
    between, text = read.line[name.end() : gives], read.text_at(gives)
    if text:
        typed = sure or "=" in between
    else:
        typed = read.command <= name.start() or between == "("
        typed = typed or not between and _macro(read.line, name)
    shell = between.strip() in ("", "=") and _in_a_shell(read.line, name)
    listed = "," in between or between.isspace()
    worded = not sure and (name["unsure"] is None or listed)
    filled = read.fills or bool(text and text[2])
    return _How(sure, worded, typed or shell, filled, shell)


def _goes_on(read: _Line, start: int, *, every: bool) -> _Call | None:
    """The call a value is, where the line ends before it does."""
    depth = 0
    for _at, depth in read.depths(start):
        if depth < 0:
            return None
    return _Call(depth, _LINES, every) if depth else None


def _filled_by(read: _Line, start: int, spans: list[tuple[int, int]]) -> _Call | None:
    """Put the texts that fill the one ending at `start`, `"uid=%s;pwd=%s"`, into `spans`: those
    after it in the call it is in. Say whether that call goes on."""
    end = next((at for at, depth in read.depths(start) if depth < 0), None)
    spans += [(at, stop) for at, stop, _filled in read.texts
              if start < at < stop and (end is None or at < end)]  # fmt: skip
    return _argument(read, start, every=True) if end is None else None


def _given_at_once(read: _Line, start: int, spans: list[tuple[int, int]]) -> _Call | None:
    """Put the texts given to several names, after `start`, into `spans`, but none that a call
    among them is given: `auth.split(":")`. Say whether their brackets go on at the next line."""
    brackets = [(start, 0), *read.depths(start)]
    level = int(read.line[start:].lstrip()[:1] in ("(", "["))
    for at, stop, _filled in read.texts[bisect_right(read.texts, start, key=itemgetter(0)) :]:
        depth = brackets[bisect_right(brackets, at, key=itemgetter(0)) - 1][1]
        if at < stop and depth == level:
            spans.append((at, stop))
    return _Call(1, _LINES, every=True) if level and brackets[-1][1] == 1 else None


def _argument(read: _Line, start: int, *, every: bool = False) -> _Call | None:
    """The call that is given what ends at `start`, `add_argument("--password",`, and goes on."""
    before = depth = lowest = 0
    for at, of_the_line in read.depths():
        before = of_the_line if at < start else before
    for _at, depth in read.depths(start):
        lowest = min(lowest, depth)
    if before + depth <= 0 and not read.line.rstrip().endswith(","):
        return None
    return _Call(max(int(before > 0) + depth - lowest, 1), _LINES, every)


def _open(line: str, spans: list[tuple[int, int]]) -> re.Pattern[str] | None:
    """The same where the last value taken out of the line goes on at the next one."""
    if not spans or spans[-1][1] < len(line):
        return None
    start = spans[-1][0]
    if _NEXT.fullmatch(line, start):
        return _A_TEXT
    return _ANY if _GOES_ON.search(line, max(start, len(line) - 40)) else None


def _before(line: str, name: re.Match[str]) -> str:
    """The end of what stands before a name."""
    return line[max(0, name.start() - 60) : name.start()]


def _macro(line: str, name: re.Match[str]) -> bool:
    return _MACRO.search(_before(line, name)) is not None


def _in_a_shell(line: str, name: re.Match[str]) -> bool:
    """`--pw ...`, `-password ...`, `%env PW ...`. A hyphen after a word opens no option."""
    option = "--" if name["sure"] is None else "-"
    before = line[max(0, name.start() - 1) : name.start()]
    if name[0].startswith(option) and before in ("", " ", "\t", "'", '"'):
        return True
    return _ENV.search(_before(line, name)) is not None


def _given(read: _Line, name: re.Match[str]) -> int | None:
    """Where the value given to a name starts, or None where none is. `[pw=perwt]` is a weight."""
    line, sure = read.line, name["sure"] is not None
    if not sure and _before(line, name).rstrip(" ").endswith("["):
        return None
    if not sure and (annotated := _ANNOTATED.match(line, name.end())):
        return annotated.end()
    if gives := _GIVES.match(line, name.end()):
        return gives.end()
    if line.startswith("(", name.end()) and _OPTION.match(name[0]):
        return name.end() + 1
    if _in_a_shell(line, name) and (shell := _SHELL.match(line, name.end())):
        return shell.end()
    return name.end() if _macro(line, name) else None


def _value(line: str, start: int, spans: list[tuple[int, int]], how: _How) -> int:
    """Put the value that starts at `start` into `spans`, where it is one, and say where to read
    on."""
    if none := _is_none(line, start, how):
        return none.end()
    if quoted := _QUOTED.match(line, start):
        if quoted["value"] and not (
            how.worded and not how.typed and not _NO_WORDS.search(quoted["value"])
        ):
            spans.append(quoted.span("value"))
        return quoted.end()
    if none := _CLOSES.match(line, start) or _none_after(line, start):
        return none.end()
    sure = how.sure or how.typed or _ASKED.match(line, start)
    value = (_ANY if sure else _MIXED if how.worded else _MIXED_OR_QUOTED).match(line, start)
    if value is None:
        return start
    spans.append((value.start("value"), len(line)))
    return len(line)


def _is_none(line: str, start: int, how: _How) -> re.Match[str] | None:
    """What stands at `start` in a password's place and is plainly none."""
    none = how.shell and _NONE_SHELL.match(line, start)
    none = none or (_NONE_TYPED if how.typed else _NONE).match(line, start)
    if not none and how.filled:
        none = _BRACED.match(line, start)
    return none or (None if how.sure else _A_COUNT.match(line, start))


def _none_after(line: str, start: int) -> re.Match[str] | None:
    """The same where the value is in the next of a call's arguments: `paste0("pwd=", pw)`."""
    after = _NEXT.match(line, start)
    return _NONE_AFTER.match(line, after.end()) if after else None


def _unnamed(line: str) -> list[tuple[int, int]]:
    found = [one for form in (_ADDRESS, _PARAMETER, _KEY_CALL, _PAIR, _ASSIGNED_RIGHT)
             for one in form.finditer(line)]  # fmt: skip
    found += [one for one in _HEADER.finditer(line) if _NO_WORDS.search(one["value"])]
    return [one.span("value") for one in found]


def _without(line: str, spans: list[tuple[int, int]]) -> str:
    """`line` with each of `spans` taken out, those that touch as one."""
    out, last = [], 0
    for start, end in sorted(spans):
        if end <= last:
            continue
        if start > last or not out:
            out += [line[last:start], _OUT]
        last = end
    return "".join(out) + line[last:]
