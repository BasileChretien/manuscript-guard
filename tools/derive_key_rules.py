"""Derive `src/manuscript_guard/data/key_rules.json` from betterleaks' rules.

    python tools/derive_key_rules.py path/to/betterleaks.toml [--fetch]

betterleaks (https://github.com/betterleaks/betterleaks, MIT, Zachary Rice) keeps in
`config/betterleaks.toml` one rule for each kind of key, token and private key it knows: a
pattern for the key, the words a file must hold before the pattern is tried, and a filter
that throws out what the pattern matched but is no key. `package` and `deposit` read the
files they would send with a part of those rules, and this script is how that part is made.
The file must be the one pinned below, by its commit and its SHA-256, so that the shipped
data is a function of a known source and of this script; `--fetch` downloads it to the path
given first, from the address written here. To move to a later betterleaks, change `SOURCE`,
run this, and read the diff of the data file.

What is taken, and why:

* A rule betterleaks gives **high** confidence, that reports on its own (no `skipReport`)
  and needs no other rule's match beside it (an optional component is dropped, a required
  one drops the rule), and whose pattern knows the key by its own shape. A rule that knows
  a key only by the name of its service written before it, `adafruit_key = "..."`, is
  left out: in a script that name comes in shapes the pattern does not know, R's `<-` among
  them, and the tool's own rule for a literal given to a key's name reads those
  (`manuscript_guard.sent.keys`). The medium and low rules are left out, the generic
  ones among them.
* The pattern as Python's `re` reads it, in ASCII as Go's RE2 reads `\\w`, `\\d`, `\\s` and
  `\\b`: RE2's ASCII classes inside a class, `[[:alnum:]]`, are written out as its syntax
  gives them (a negated one beside other members has no Python form, and leaves its rule
  out), RE2's `\\z` is Python's `\\Z`, and a flag RE2 lets stand in the middle of a pattern,
  `(?i)`, becomes a group of its own to the end of the group it stands in. A rule whose
  pattern Python still refuses is left out, and named on the standard error.
* Of the filter: the entropy floor of the key, its exclusions (`matchesAny`,
  `containsAny`) and what it must match (`!matchesAny`), and the global filter's
  placeholders. A clause on the file's path is dropped: it lets one file of one project
  through. `tokenRatio`, how far the key reads as words to a language model's tokenizer,
  cannot be computed without that tokenizer, and the tool asks its own question instead of
  every rule (`manuscript_guard.sent.keys.word_like`). A rule with any other filter is left
  out, and named.

The rules are never run against a provider: betterleaks' `validate`, `analyze` and `revoke`
are not taken, and the tool sends no key anywhere.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "src" / "manuscript_guard" / "data" / "key_rules.json"
LICENCE_OUT = OUT.with_name("key_rules_LICENSE.txt")

#: The file this data is a function of.
SOURCE = {
    "project": "betterleaks",
    "repository": "https://github.com/betterleaks/betterleaks",
    "commit": "562c94ae6cf2ee471d22d06acac23c71bcb1cee8",
    "path": "config/betterleaks.toml",
    "sha256": "d0bcc9fc06fbbd14c97a49a3d50eb6ee62be64bef18ccab74b86eab3767f2355",
    "licence": "MIT",
}
RAW = "https://raw.githubusercontent.com/betterleaks/betterleaks"
#: betterleaks' notice, as its LICENSE file at the commit above gives it.
NOTICE = """MIT License

Copyright (c) 2026 Zachary Rice

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

BACKSLASH = chr(92)
#: RE2's ASCII classes, as its syntax gives them (github.com/google/re2/wiki/Syntax),
#: written as the members of a Python class.
ASCII_CLASSES = {
    "alnum": "0-9A-Za-z",
    "alpha": "A-Za-z",
    "ascii": "\\x00-\\x7f",
    "blank": "\\t ",
    "cntrl": "\\x00-\\x1f\\x7f",
    "digit": "0-9",
    "graph": "!-~",
    "lower": "a-z",
    "print": " -~",
    "punct": "!-/:-@\\[-`{-~",
    "space": "\\t\\n\\v\\f\\r ",
    "upper": "A-Z",
    "word": "0-9A-Za-z_",
    "xdigit": "0-9A-Fa-f",
}
#: One of them inside a class, `[:alnum:]`, or its negation, `[:^alnum:]`.
_ASCII_CLASS = re.compile(r"\[:(\^?)([a-z]+):\]")
#: An escape inside a class, one item to RE2 whatever its length: one character, `\x41`,
#: `\x{41}` or an octal number, or a class of them, `\d`, `\w`, `\s`, their
#: capitals, `\pL` or `\p{Greek}`.
_ESCAPE = re.compile(r"\\(?:x\{[0-9A-Fa-f]+\}|x[0-9A-Fa-f]{2}"
                     r"|[pP]\{[^}]*\}|[pP][A-Za-z]|[0-7]{1,3}|.)", re.S)
#: The escapes that are a class of characters to RE2, which starts no range.
_CLASS_ESCAPE = re.compile(r"\\[dDwWsSpP]")
#: A class whose one item is a negated one, `[[:^alpha:]]`, from after its `[` and `^`.
_NEGATED_ALONE = re.compile(r"\[:\^([a-z]+):\]\]")
#: What a rule that knows its key by the service's name before it writes between the two.
_NAMED_BEFORE = re.compile(re.escape(r"[ \t\w.-]{0,20}"))
_SECRET = r'finding\["secret"\]'
_ENTROPY = re.compile(r"entropy\(" + _SECRET + r"\)\s*(<=|<)\s*([\d.]+)")
_LIST = r"\[((?:\s*(?:`[^`]*`|\"(?:[^\"\\]|\\.)*\")\s*,?)*)\s*\]"
_MATCHES = re.compile(r"(!?)matchesAny\(" + _SECRET + r",\s*" + _LIST + r"\)")
_CONTAINS = re.compile(r"containsAny\(" + _SECRET + r",\s*" + _LIST + r"\)")
_PATH = re.compile(r"matchesAny\(attributes\[\"path\"\],\s*" + _LIST + r"\)")
_TOKENS = re.compile(r"tokenRatio\(" + _SECRET + r"\)\s*>=\s*[\d.]+")
_ITEM = re.compile(r"`([^`]*)`|\"((?:[^\"\\]|\\.)*)\"")


def _items(listed: str) -> list[str]:
    """The strings of a CEL list: raw between backticks, escaped between double quotes."""
    out = []
    for raw, quoted in _ITEM.findall(listed):
        out.append(raw if raw or not quoted else json.loads(f'"{quoted}"'))
    return out


def _group_end(pattern: str, at: int) -> int:
    """Where the group that holds `at` closes, or the pattern's end."""
    depth, j = 0, at
    while j < len(pattern):
        c = pattern[j]
        if c == BACKSLASH:
            j += 2
            continue
        if c == "[":
            j += 1
            j += pattern[j] == "^"
            j += pattern[j] == "]"
            while pattern[j] != "]":
                j += 2 if pattern[j] == BACKSLASH else 1
        elif c == "(":
            depth += 1
        elif c == ")":
            if depth == 0:
                return j
            depth -= 1
        j += 1
    return j


def _members(name: str) -> str:
    """The members of RE2's ASCII class `name` for a Python class; a name RE2 does not know
    is its error, and leaves the rule out (`derive`)."""
    if name not in ASCII_CLASSES:
        raise ValueError(f"[:{name}:] is no ASCII class of RE2's")
    return ASCII_CLASSES[name]


def _ascii_class(found: re.Match[str]) -> str:
    """The members of RE2's ASCII class `found` names, `[:alnum:]` inside a class, for a
    Python class. A negated one beside other members has no such form, and leaves the rule
    out (`derive`); alone in its class it is written as its complement (`_plain_classes`)."""
    if found[1]:
        raise ValueError(f"RE2's negated ASCII class [:^{found[2]}:] beside other members "
                         "has no form in a Python class")  # fmt: skip
    return _members(found[2])


def _plain_classes(pattern: str) -> str:
    """Each `[` inside a character class escaped, and one of each doubled `&`, `-`, `|` or `~`
    there, the `-` that ends a range, otherwise the first: RE2 reads them as themselves, and
    Python warns that it may read them as sets one day. RE2's ASCII classes there,
    `[[:alnum:]]`, are written out: Python reads `[:alnum:]` as seven characters, and
    Airtable's rule found no token of Airtable's."""
    out, j = [], 0
    while j < len(pattern):
        c = pattern[j]
        if c == BACKSLASH:
            out.append(pattern[j : j + 2])
            j += 2
            continue
        if c != "[":
            out.append(c)
            j += 1
            continue
        out.append("[")
        j += 1
        if pattern[j] == "^":
            out.append("^")
            j += 1
        if (alone := _NEGATED_ALONE.match(pattern, j)) is not None:
            # `[[:^alpha:]]` is `[^A-Za-z]`, and `[^[:^digit:]]` is `[0-9]`.
            negated = out[-1] == "^"
            if negated:
                out.pop()
            out.append(("" if negated else "^") + _members(alone[1]) + "]")
            j = alone.end()
            continue
        # What the item before is, as RE2 reads a class: a single character, which a `-`
        # after it makes a range's start; the `-` of a range, after which the next item is
        # one character, a `[` included (round 1 of #951); a named class or a class escape,
        # which starts no range, so a `-` after it is written `\-` where anything but `]`
        # follows, lest Python start one from the last member it writes (round 2); or
        # another.
        prev = "none"
        if pattern[j] == "]":
            out.append(BACKSLASH + "]")
            j += 1
            prev = "single"
        while pattern[j] != "]":
            c = pattern[j]
            if c == "[" and prev != "range" and (named := _ASCII_CLASS.match(pattern, j)):
                out.append(_ascii_class(named))
                j = named.end()
                prev = "named"
                continue
            # A `-` after a single character, and before anything but `]`: a range's operator.
            starts_range = c == "-" and prev == "single" and pattern[j + 1] != "]"
            if c == BACKSLASH:
                escape = _ESCAPE.match(pattern, j)
                width = escape.end() - j if escape else 2
                out.append(pattern[j : j + width])
                if prev != "range" and _CLASS_ESCAPE.match(pattern, j):
                    prev = "named"
                    j += width
                    continue
            else:
                width = 1
                # A doubled sign is a set operation Python warns of, so one is escaped: the
                # `-` that ends a range, never a range's operator (round 3 of #951).
                doubled = c in "&-|~" and pattern[j + 1] == c and not starts_range
                ends_range = c == "-" and prev == "range"
                after_class = c == "-" and prev == "named" and pattern[j + 1] != "]"
                escaped = c == "[" or doubled or ends_range or after_class
                out.append(BACKSLASH + c if escaped else c)
            if prev == "range":
                prev = "end"
            elif starts_range:
                prev = "range"
            else:
                prev = "single"
            j += width
        out.append("]")
        j += 1
    return "".join(out)


def python_pattern(pattern: str) -> str:
    """An RE2 pattern as Python's `re` reads it, flags ASCII."""
    pattern = _plain_classes(pattern.replace(BACKSLASH + "z", BACKSLASH + "Z"))
    while (flag := re.search(r"(?<!^)\(\?i\)", pattern)) is not None:
        end = _group_end(pattern, flag.end())
        pattern = (pattern[: flag.start()] + "(?i:" + pattern[flag.end() : end] + ")"
                   + pattern[end:])  # fmt: skip
    return pattern


def read_filter(text: str) -> dict | None:
    """What of a rule's filter the tool keeps, or None where it cannot keep all that
    decides: `below` the entropy floor (a key of at most that entropy, or below it with
    `strict`, is none), `not` what a key may not match, `only` what it must, and `lacks`
    what it may not hold."""
    rest = text
    kept: dict = {}
    if (found := _ENTROPY.search(rest)) is not None:
        kept["entropy_at_most" if found[1] == "<=" else "entropy_below"] = float(found[2])
        rest = rest.replace(found[0], "", 1)
    for found in list(_MATCHES.finditer(rest)):
        try:
            written = [python_pattern(item) for item in _items(found[2])]
        except ValueError:
            return None  # a class Python cannot write (round 1 of #951)
        kept.setdefault("only" if found[1] else "not", []).extend(written)
        rest = rest.replace(found[0], "", 1)
    for found in list(_CONTAINS.finditer(rest)):
        kept.setdefault("lacks", []).extend(_items(found[1]))
        rest = rest.replace(found[0], "", 1)
    rest = _PATH.sub("", _TOKENS.sub("", rest))
    rest = re.sub(r"//[^\n]*", "", rest)
    if re.sub(r"[\s|()]", "", rest):
        return None
    return kept


def _compiles(pattern: str) -> bool:
    """Whether Python's `re` takes the pattern without an error or a warning."""
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        try:
            re.compile(pattern, re.ASCII)
        except (re.error, FutureWarning, DeprecationWarning):
            return False
    return True


def _keys_as_digests(kept: dict, pattern: str) -> dict:
    """The filter, with each exclusion that is itself a key of the rule's shape, a key a
    provider's documentation published, kept as the SHA-256 of the key (`not_sha256`), so
    that the data file holds no key for a scanner of pushed commits to stop."""
    compiled = re.compile(pattern, re.ASCII)
    plain, digests = [], []
    for excluded in kept.get("not", []):
        literal = not set(excluded) & set(".^$*+?{}[]|()" + BACKSLASH)
        if literal and compiled.search(excluded + "\n"):
            digests.append(hashlib.sha256(excluded.encode("utf-8")).hexdigest())
        else:
            plain.append(excluded)
    out = {k: v for k, v in kept.items() if k != "not"}
    if plain:
        out["not"] = plain
    if digests:
        out["not_sha256"] = sorted(digests)
    return out


def derive(text: str) -> tuple[dict, list[str]]:
    """The data file's content, and the rules left out with why."""
    import tomllib

    config = tomllib.loads(text)
    placeholders = read_filter(config.get("filter", ""))
    if placeholders is None or not all(map(_compiles, placeholders.get("not", []))):
        raise SystemExit("the global filter is not one this script reads")
    rules, left = [], []
    for rule in sorted(config["rules"], key=lambda r: r["id"]):
        name = rule["id"]
        if rule.get("confidence") != "high" or rule.get("skipReport") or "regex" not in rule:
            continue
        if _NAMED_BEFORE.search(rule["regex"]):
            continue
        if any(not part.get("optional") for part in rule.get("components", [])):
            left.append(f"{name}: needs another rule's match beside it")
            continue
        try:
            pattern = python_pattern(rule["regex"])
        except ValueError as refused:
            left.append(f"{name}: {refused}")
            continue
        if not _compiles(pattern):
            left.append(f"{name}: Python's re refuses its pattern")
            continue
        kept = read_filter(rule.get("filter", ""))
        tried = kept.get("not", []) + kept.get("only", []) if kept is not None else []
        if kept is None or not all(map(_compiles, tried)):
            left.append(f"{name}: its filter decides by more than this script reads")
            continue
        entry = {"id": name, "pattern": pattern, "keywords": sorted(rule.get("keywords") or [])}
        if rule.get("valueGroup"):
            entry["group"] = rule["valueGroup"]
        entry.update(_keys_as_digests(kept, pattern))
        rules.append(entry)
    document = {
        "about": "Key rules taken from betterleaks by tools/derive_key_rules.py; never edit "
                 "by hand. key_rules_LICENSE.txt holds betterleaks' notice.",
        "source": SOURCE,
        "placeholders": placeholders,
        "rules": rules,
    }  # fmt: skip
    return document, left


def render(document: dict) -> str:
    return json.dumps(document, indent=1, ensure_ascii=True, sort_keys=False) + "\n"


def licence() -> str:
    return (f"The rules in key_rules.json are taken from betterleaks, {SOURCE['repository']},\n"
            f"file {SOURCE['path']} at commit {SOURCE['commit']}, under this notice:\n\n"
            + NOTICE)  # fmt: skip


def read_source(path: Path) -> str:
    data = path.read_bytes()
    found = hashlib.sha256(data).hexdigest()
    if found != SOURCE["sha256"]:
        raise SystemExit(f"{path} has SHA-256 {found}, and the rules are derived from the "
                         f"file whose SHA-256 is {SOURCE['sha256']} only")  # fmt: skip
    return data.decode("utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("source", type=Path, help="betterleaks.toml at the pinned commit")
    parser.add_argument("--fetch", action="store_true", help="download it to that path first")
    args = parser.parse_args(argv)
    if args.fetch:
        url = f"{RAW}/{SOURCE['commit']}/{SOURCE['path']}"
        with urllib.request.urlopen(url, timeout=60) as answer:  # noqa: S310
            args.source.write_bytes(answer.read())
    document, left = derive(read_source(args.source))
    OUT.write_bytes(render(document).encode("utf-8"))
    LICENCE_OUT.write_bytes(licence().encode("utf-8"))
    for why in left:
        print(f"left out: {why}", file=sys.stderr)
    print(f"wrote {OUT.relative_to(REPO)}: {len(document['rules'])} rules; "
          f"{LICENCE_OUT.relative_to(REPO)}")  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
