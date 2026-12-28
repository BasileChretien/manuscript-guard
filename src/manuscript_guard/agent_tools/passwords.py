"""The passwords typed in a script with their name beside them, which `sent.keys` does not know:
taken out of code before it goes to a model's provider.

`sent.keys` reads for the findings too, where each false alarm is an author's time, so it asks much
of a value before it calls one a password. Here it is the other way round: what is taken out by
mistake costs a line of a script, and what is left in has been sent. The ways to write a password do
not end (rounds 1 and 2 of #1315), so after a name that is a password's and nothing else, **what
stands there goes, to the end of the line**, but for two things.

- What is plainly no password stays: nothing, `NULL`, a variable called as one (`args.password`,
  `&dbpw`, `{pw}`), and a call that asks for it (`Sys.getenv("PW")`, `getpass()`). A default given
  with it, `os.getenv("PW") or "..."`, is no such thing.
- A value whole in its quotes, with no quote of its kind in it, goes alone: the query of a cohort
  may stand after it.

`pw`, `pass` and `token` are other things as often: a survey's weight, an exam passed, a word of a
text. After those a value goes where it is in quotes, or mixes letters and digits as a password
does. The rest is what has no name before it: an address, a request's header, `"..." -> password`.
"""

from __future__ import annotations

import re

from manuscript_guard.sent.keys import WITHHELD

#: How long what a pattern looks beyond may be: a script can have a table of 400,000 characters on
#: one line, and a pattern that looked to its end from each of its letters would take hours.
_LONG = 500
_SURE = (r"(?:pwd|passw(?:or)?[dt]|passphrase|mot[ _-]?de[ _-]?passe|kennwort|contrase[nñ]a|secret"
         r"|(?:api|access|account|secret|private)[_-]?key"
         r"|(?:auth|access|api|bearer|redcap|refresh)[_-]?token)s?")  # fmt: skip
#: What is called so and may be something else. `bypass` is an operation.
_UNSURE = r"(?<!by)(?<!com)pass|pw"
_NAME = re.compile(rf"(?<![\w-])[\w-]{{0,40}}?(?:(?P<sure>{_SURE})|(?P<unsure>{_UNSURE})"
                   r"|token|authorization)\d{0,2}(?![\w-])", re.IGNORECASE)  # fmt: skip
#: What gives a value to the name before it: `<-`, `=`, `:`; the next of a call's texts,
#: `"password", "..."`; a text after a space, as SQL and Stata write.
_GIVES = re.compile(
    r"[\"'`\]]{0,3}[ \t]{0,40}(?:<<?-|:=|=>|=(?![=~])|:(?![:=]))"
    r"|[\"'][ \t]{0,40},[ \t]{0,40}(?=[rbu]{0,2}[\"']|\Z)|[ \t]{1,40}(?=[\"'][^\s\"'+,)])",
    re.IGNORECASE)  # fmt: skip
#: Stata's option, `password(...)`, and its macros, `global password ...`.
_OPTION = re.compile(r"(?i)(?:pwd|passw(?:or)?d|pass|pw)\Z")
_MACRO = re.compile(r"(?i)(?:^|[;{])[ \t]*(?:qui\w*[ \t]+)?(?:loc\w*|gl\w*|sca\w*)[ \t]+\Z")
#: A value that is still to come, on the next line. After `if not password:` none is.
_TO_COME = re.compile(r"[ \t]*(?:\\|///.*|\.\.\.)?\Z", re.DOTALL)
_BLOCK = re.compile(r"[ \t]*(?:if|elif|else|while|for|with|case|def|class|except)\b.*:[ \t]*\Z")
#: A value that goes on at the next line, whatever has been taken of it: `paste0(`, a text of many
#: lines, `"..." +`.
_GOES_ON = re.compile(r"(?:[(\[{+&\\]|\"{3}|'{3})[ \t]*\Z")

_CALLED = rf"[\w-]{{0,40}}?(?:{_SURE}|pass|pw|token)\d{{0,2}}"
_OF = r"(?:\w{1,40}(?:\.|::?:?|\$)){0,4}"
_ASKS = (r"(?:getenv|environ(?:\.get)?|env|getwd|getcwd|get_?pass|key_get|ask\w{0,20}|readline"
         r"|input|read_?lines|symget|get_?secret)")  # fmt: skip
_TEXT = r"(?:\w{1,40}[ \t]*=[ \t]*)?(?:[\"'][^\"'()]{0,120}[\"']|[\w.]{0,60})"
_ENDS = r"(?=[ \t]*(?:[,;)\]}#\"'\0]|\|>|%>%|for\b|if\b|\Z))"
#: What stands in a password's place and is none.
_NONE = re.compile(
    rf"[ \t]*(?:[\"']?\0[\"']?"  # `sent.keys` has taken it out.
    r"|(?=[,;)\]}])"  # Nothing is given.
    rf"|(?:none|null|na|true|false|t|f|missing|str|string|bytes|character|optional\[\w+\]){_ENDS}"
    rf"|&{{1,2}}\w{{1,40}}\.?{_ENDS}|`\w{{1,40}}'{_ENDS}|\$\{{?\w{{1,40}}\}}?{_ENDS}"
    rf"|\{{{{0,2}}[ \t]*(?:[\w.$]{{0,80}}[.$])?{_CALLED}[ \t]*\}}{{1,2}}{_ENDS}"
    rf"|(?:[\w.$@:]{{0,80}}[.$@:])?(?:{_CALLED}|key){_ENDS}"
    rf"|[\w.$]{{1,80}}\[{{1,2}}[\"']{_CALLED}[\"']\]{{1,2}}{_ENDS}"
    rf"|{_OF}(?:{_ASKS}(?:\([ \t]*{_TEXT}[ \t]*\)|\[{_TEXT}\])"
    rf"|(?:key_get|get_password)\([ \t]*{_TEXT}[ \t]*,[ \t]*{_TEXT}[ \t]*\))"
    rf"(?:\[\d\]|\.\w{{1,20}}\(\)){{0,3}}{_ENDS})", re.IGNORECASE)
#: Nothing is given, and the text it would stand in ends.
_CLOSES = re.compile(r"[ \t]*[\"'][ \t]*(?:[;)\]}]|\Z)")
#: From one text to the next in which the value is: `"pwd=", pw`, `"Bearer " + "..."`.
_NEXT = re.compile(r"[ \t]*[\"'][ \t]*(?:[,+&.]|\|\|)[ \t]*")
#: A value whole in its quotes.
_QUOTED = re.compile(r"[ \t]*[rbuf]{0,2}([\"'])(?P<value>(?:(?!\1)[^\\])*)\1"
                     r"(?=[ \t]*(?:[,;)\]}:#]|\|>|%>%|\Z))", re.IGNORECASE | re.DOTALL)
#: Letters and digits mixed, which no word, no number and no `perwt2010` is.
_MIX = r"(?=[^\s;(]{6})(?=[^\s;(]{0,60}\d[^\s;(\d]{0,60}[A-Za-z])"
_MIXED = re.compile(rf"[ \t]*(?P<value>{_MIX})")
_MIXED_OR_QUOTED = re.compile(rf"[ \t]*(?P<value>[\"']|{_MIX})")
_ANY = re.compile(r"[ \t]*(?P<value>)")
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
_ASSIGNED_RIGHT = re.compile(rf"(?P<value>[\"'][^\"']{{1,{_LONG}}}[\"'])[ \t]*->>?[ \t]*"
                             rf"{_CALLED}\b", re.IGNORECASE)  # fmt: skip
#: What a line with any of these holds.
_WORTH = re.compile(r"(?i)pwd|pass|pw|kennwort|contrase|secret|token|key|bearer|basic|auth|cred"
                    r"|login|sig|://")  # fmt: skip
#: What stands for a key already taken out while a line is read.
_OUT = "\0"


def without_passwords(code: str) -> str:
    """`code`, whose keys `sent.keys` has taken out, without these either."""
    out: list[str] = []
    waits: re.Pattern[str] | None = None  # What a value that is still to come starts with.
    for line in code.replace(WITHHELD, _OUT).split("\n"):
        spans, start = [], 0
        if waits and line.strip():
            start = _value(line, 0, spans, sure=True) if waits.match(line) else 0
            waits = _open(line, spans)
        if start < len(line) and _WORTH.search(line):
            waits = _named(line, start, spans)
        if _WORTH.search(line):
            spans += _unnamed(line)
        out.append(_without(line, spans))
    return "\n".join(out).replace(_OUT, WITHHELD)


def _named(line: str, start: int, spans: list[tuple[int, int]]) -> re.Pattern[str] | None:
    """Put what follows each password's name into `spans`. Where the last one's value is still to
    come, on the next line, what it starts with."""
    while name := _NAME.search(line, start):
        start, sure = name.end(), name["sure"] is not None
        if (gives := _given(line, name)) is None:
            continue
        listed = "," in line[name.end() : gives]
        if _TO_COME.match(line, gives):
            return None if not sure or _BLOCK.match(line) else _A_TEXT if listed else _ANY
        listed = listed or line[name.end() : gives].isspace()
        worded = not sure and (name["unsure"] is None or listed)
        start = _value(line, gives, spans, sure=sure, worded=worded)
    return _open(line, spans)


def _open(line: str, spans: list[tuple[int, int]]) -> re.Pattern[str] | None:
    """The same where the last value taken out of the line goes on at the next one."""
    if not spans or spans[-1][1] < len(line):
        return None
    start = spans[-1][0]
    if _NEXT.fullmatch(line, start):
        return _A_TEXT
    return _ANY if _GOES_ON.search(line, max(start, len(line) - 40)) else None


def _given(line: str, name: re.Match[str]) -> int | None:
    """Where the value given to a name starts, or None where none is. `[pw=perwt]` is a weight."""
    before = line[max(0, name.start() - 60) : name.start()]
    if not name["sure"] and before.rstrip(" ").endswith("["):
        return None
    if gives := _GIVES.match(line, name.end()):
        return gives.end()
    if line.startswith("(", name.end()) and _OPTION.match(name[0]):
        return name.end() + 1
    if _MACRO.search(before):
        return name.end()
    return None


def _value(line: str, start: int, spans: list[tuple[int, int]], *, sure: bool,
           worded: bool = False) -> int:  # fmt: skip
    """Put the value that starts at `start` into `spans`, where it is one, and say where to read on.
    `sure` where the name is a password's and nothing else, `worded` where it is often a word's."""
    if none := _NONE.match(line, start):
        return none.end()
    if quoted := _QUOTED.match(line, start):
        if quoted["value"] and not (worded and not _NO_WORDS.search(quoted["value"])):
            spans.append(quoted.span("value"))
        return quoted.end()
    if none := _CLOSES.match(line, start) or _none_after(line, start):
        return none.end()
    value = (_ANY if sure else _MIXED if worded else _MIXED_OR_QUOTED).match(line, start)
    if value is None:
        return start
    spans.append((value.start("value"), len(line)))
    return len(line)


def _none_after(line: str, start: int) -> re.Match[str] | None:
    """The same where the value is in the next of a call's arguments: `paste0("pwd=", pw)`."""
    after = _NEXT.match(line, start)
    return _NONE.match(line, after.end()) if after else None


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
