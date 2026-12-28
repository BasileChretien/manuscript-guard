"""The passwords typed in a script with their name beside them, in the forms `sent.keys` does not
know: taken out of code before it goes to a model's provider.

`sent.keys` reads for the findings too, where each false alarm is an author's time, so it asks much
of a value before it calls one a password. Here nothing is asked: what is taken out by mistake costs
a word of a script, and what is left in has been sent. So a value in one of these forms is taken out
whatever it is, but for what follows `Bearer` or `Basic`, which are words of prose as well.

- In a string: the connection to a database, `"server=srv;uid=ada;pwd=..."`, `'host=srv
  password=... user=ada'`, and SAS's `connect to odbc (user=ada password=...)`.
- In an address: `postgresql://ada:...@server`, `https://server/export?token=...`.
- In a request's header: `Bearer ...`, `Basic ...`.
- `pw <- "..."` and `passphrase = "..."`, `password: str = "..."` in Python, `%let pw = ...;` in
  SAS, and Stata's option, `password(...)`.
"""

from __future__ import annotations

import re

from manuscript_guard.sent.keys import WITHHELD

#: What a password or a key is called, alone or at the end of a longer name: `db_password`.
_CALLED = (r"(?:[\w-]{0,40}?(?:pwd|passw(?:or)?d|passphrase|secret|token"
           r"|(?:api|access|account)[_-]?key)"
           r"|(?:[\w-]{0,40}[_-])?(?:pass|pw))")
_NAME = rf"(?<![\w.$@-]){_CALLED}"
#: How long what a form looks beyond may be: a script can have a table of 400,000 characters on one
#: line, and a form that looked to its end from each of its letters would take hours.
_LONG = 500
_FORMS = [re.compile(form, re.IGNORECASE) for form in (
    # A name `sent.keys` does not take for a password's: `pw <- "..."`, `cfg$pass = "..."`.
    rf"(?<![\w-]){_CALLED}[\"'`]?\]?[ \t]{{0,40}}(?:<<?-|:=|=>|=(?!=)|:)[ \t]{{0,40}}[rbuf]{{0,2}}"
    rf"[\"'](?P<value>[^\"']{{1,{_LONG}}})[\"']",
    rf"%let[ \t]{{1,40}}{_CALLED}[ \t]{{0,40}}=[ \t]{{0,40}}(?P<value>[^\s;]+)",
    # After a `;` or where a string begins. A value in braces may hold a `;`.
    rf"[\"';][ \t]{{0,40}}{_CALLED}[ \t]{{0,40}}=(?!=)[ \t]{{0,40}}"
    rf"(?P<value>\{{[^}}]{{0,{_LONG}}}\}}+|[^;\"']+)",
    # Up to a `;` or the end of a string that began on another line. A call or an item of a
    # list, `password=load("...")`, goes on after its bracket.
    rf"{_NAME}=(?P<value>[^\s;\"']{{0,{_LONG}}}[^\s;\"'(\[{{,=])(?=[;\"'])",
    # With only spaces between it and the next, or the last of a row in brackets.
    rf"{_NAME}=(?P<value>[^\s;\"']{{0,{_LONG}}}[^\s;\"',])(?=[ \t]{{1,40}}[\w-]{{1,40}}=(?!=))",
    rf"=[^\s,;\"']{{1,200}}[ \t]{{1,40}}{_CALLED}=(?P<value>[^\s;\"',]{{1,{_LONG}}}?)"
    r"(?=[ \t]{0,40}\))",
    rf"[?&]{_CALLED}=(?P<value>[^&\"'\s#;]+)",
    rf"://[^\s/:@\"']{{0,200}}:(?P<value>[^\s\"']{{1,{_LONG}}})@",
    rf"{_NAME}[ \t]{{0,40}}:[ \t]{{0,40}}[\w.\[\]| ]{{1,60}}=[ \t]{{0,40}}[rbuf]{{0,2}}"
    rf"[\"'](?P<value>[^\"']{{1,{_LONG}}})[\"']",
    r"(?<![\w.$@-])(?:pwd|passw(?:or)?d|pass|pw)\([ \t]{0,40}[\"']?"
    rf"(?P<value>[^)\"']{{1,{_LONG}}})[\"']?[ \t]{{0,40}}\)",
)]  # fmt: skip
#: `paste("Bearer", "...")` too.
_HEADER = re.compile(r"\b(?:Bearer|Basic|Token)(?:[ \t]+|[\"'][ \t]*,[ \t]*[\"'])"
                     r"(?P<value>[\w.~+/=|-]{12,})", re.IGNORECASE)  # fmt: skip
#: What no words hold, "characteristics" and "Sys.getenv" for two: a number, or a capital in one.
_NO_WORDS = re.compile(r"\d|[A-Za-z][A-Z]")
#: What a line with any of these forms holds.
_WORTH = re.compile(r"(?i)pwd|pass|pw|secret|token|key|bearer|basic|://")
#: What stands for a key already taken out while a line is read: no form ends inside it.
_OUT = "\0"


def without_passwords(code: str) -> str:
    """`code`, whose keys `sent.keys` has taken out, without these either."""
    lines = code.replace(WITHHELD, _OUT).split("\n")
    return "\n".join(_line(one) if _WORTH.search(one) else one for one in lines).replace(
        _OUT, WITHHELD)  # fmt: skip


def _line(line: str) -> str:
    spans = [found.span("value") for form in _FORMS for found in form.finditer(line)]
    spans += [found.span("value") for found in _HEADER.finditer(line)
              if _NO_WORDS.search(found["value"])]  # fmt: skip
    out, last = [], 0
    for start, end in sorted(spans):
        if end <= last:
            continue
        if start > last or not out:
            out += [line[last:start], _OUT]
        last = end
    return "".join(out) + line[last:]
