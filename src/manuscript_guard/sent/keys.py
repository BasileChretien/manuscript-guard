"""Keys, tokens, passwords and private keys in a file that would be sent.

Two readings, and a key either finds is a failure that nobody signs off: the remedy is to
read the key from the environment and to revoke it, since a key that has been in a pushed
commit is public already (Basile, 2026-12-02).

- **A key by its own shape**, as betterleaks knows it (`data/key_rules.json`, derived by
  `tools/derive_key_rules.py`): `sk-proj-…`, `ghp_…`, `AKIA…`, `-----BEGIN … PRIVATE
  KEY-----` and some two hundred more. A rule is tried only where the file holds one of its
  words, and what its pattern matches is a key only past the rule's entropy floor, its
  exclusions and betterleaks' placeholders, and where it does not read as words
  (`word_like`), the tool's own question in place of betterleaks' `tokenRatio`.
- **A literal given to a key's name** (`ASSIGNED`): `token = "…"`, `api_key <- "…"`,
  `"password": "…"`, `PGPASSWORD=…`, in any language's shape. A REDCap token, a database
  password and most research services' keys have no shape of their own, and this is how
  they are found. A name for a key wants a value that reads as a key: sixteen characters at
  least, letters and digits, and no file's name or address. A name for a password wants any
  value of four characters or more that is no placeholder.

A finding names the file, the line and the kind of key, and never the key: the tool's report
is printed, kept in CI logs and pasted into issues. No key is ever sent anywhere to be
tried, and nothing here opens a connection.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from functools import cache, lru_cache
from importlib import resources

from manuscript_guard.said import say

#: How much of a file is read at once, and how much of the end of one piece is read again
#: with the next, so that a key across the cut, a private key's lines among them, is whole
#: in one of them.
PIECE = 1 << 22
OVERLAP = 1 << 14
#: The longest word, in small letters, and the longest number a name is made of.
WORD, NUMBER = 12, 4
#: What a finding's text says in place of a key it would quote (`withheld`).
WITHHELD = "[key withheld]"
_RUN = re.compile(r"[A-Za-z0-9]+")


@dataclass(frozen=True)
class Key:
    """One key in a file: its line, and what kind of key it is, never the key."""

    line: int
    kind: str


@dataclass(frozen=True)
class _Rule:
    name: str
    pattern: re.Pattern
    keywords: tuple[str, ...]
    group: int | None
    at_most: float | None
    below: float | None
    excluded: tuple[re.Pattern, ...]
    required: tuple[re.Pattern, ...]
    lacks: tuple[str, ...]
    #: The SHA-256 of each key a provider published, which is no one's.
    published: frozenset[str] = frozenset()


def _compiled(patterns) -> tuple[re.Pattern, ...]:
    return tuple(re.compile(p, re.ASCII) for p in patterns or ())


@cache
def _document() -> dict:
    text = resources.files("manuscript_guard.data").joinpath("key_rules.json").read_text(
        encoding="utf-8")  # fmt: skip
    return json.loads(text)


#: How betterleaks ends a rule whose key runs to some length: before a quotation mark, a
#: space, a `;`, a `)`, an escaped line break or the end of the text, or before a character its
#: key is not made of.
_ENDS = re.compile(
    r"\(\?:\\\\\?\['\"\\x60\]\|\[\\s;\)?\]\|\\\\\[nr\]\|\$\)\Z"
    r"|\(\?:\[\^[^\]]+\]\|(?:\$|\\Z)\)\Z"
    r"|\(\?:\$\|\[\^[^\]]+\]\)\Z"
)
#: How it begins one, at a word's edge or after a character its key is not made of; and any
#: other word's edge.
_BEGINS = re.compile(r"\A((?:\(\?i\))?)(?:\\b|\(\?:\^\|\[\^[^\]]+\]\))")
_EDGE = re.compile(r"(?<!\\)((?:\\\\)*)\\b")
#: A word's edge, where a `_` meets a letter or a digit as well.
_ANY_EDGE = r"(?:\b|(?<=_)(?=[0-9A-Za-z])|(?<=[0-9A-Za-z])(?=_))"


def _widened(pattern: str) -> str:
    """A rule's pattern with its key beginning and ending wherever no letter and no digit
    stands beside it, so that it finds each key the rule finds and more. betterleaks reads
    code, where a key stands between quotation marks: 129 of the 221 rules as it writes them
    know no key in a sentence, before a full stop, a comma, a `]` or a `/`, and those that end
    or begin at a word's edge none beside the `_` of emphasis (2026-12-24)."""
    ended = _ENDS.sub(lambda found: "(?![0-9A-Za-z])", pattern)
    begun = _BEGINS.sub(lambda found: found[1] + "(?<![0-9A-Za-z])", ended)
    return _EDGE.sub(lambda found: found[1] + _ANY_EDGE, begun)


#: The rules whose first group is a part of the key, not the key, which is said whole.
_WHOLE = frozenset({"jwt-base64", "microsoft-teams-webhook"})
#: The rules whose key need not hold one of the words they are tried for, Twilio's `SK` and 32
#: hex digits: tried on every text the tool prints (`_merged`). A key of any other rule holds
#: one (`tests/test_sent.py` reads each pattern for it).
_WORD_ELSEWHERE = frozenset({
    "airtable-personnal-access-token", "facebook-access-token",
    "gcp-application-default-credentials", "ionic-personal-access-token", "jwt",
    "miro-access-token", "resend-api-key.1", "sidekiq-sensitive-url",
    "slack-config-access-token", "slack-webhook-url", "twilio-api-key", "vault-service-token",
})  # fmt: skip


@cache
def _rules() -> tuple[tuple[_Rule, ...], tuple[re.Pattern, ...], tuple[str, ...]]:
    document = _document()
    rules = tuple(
        _Rule(r["id"], re.compile(_widened(r["pattern"]), re.ASCII), tuple(r["keywords"]),
              r.get("group"), r.get("entropy_at_most"), r.get("entropy_below"),
              _compiled(r.get("not")), _compiled(r.get("only")), tuple(r.get("lacks") or ()),
              frozenset(r.get("not_sha256") or ()))
        for r in document["rules"]
    )  # fmt: skip
    placeholders = document["placeholders"]
    return rules, _compiled(placeholders.get("not")), tuple(placeholders.get("lacks") or ())


@lru_cache(maxsize=256)
def _tried(present: frozenset[str]) -> tuple[_Rule, ...]:
    """The rules of the words in `present`, in their order. Most texts a finding holds have the
    same few, and choosing among all the rules was near half of the reading of one."""
    return tuple(rule for rule in _rules()[0] if present.intersection(rule.keywords))


@cache
def _keywords() -> frozenset[str]:
    """Every rule's words, each looked for once in a file however many rules have it: read
    without compiling a pattern."""
    return frozenset(w for rule in _document()["rules"] for w in rule["keywords"])


@cache
def _words_elsewhere() -> frozenset[str]:
    """The words of the rules of `_WORD_ELSEWHERE`."""
    return frozenset(w for rule in _document()["rules"] if rule["id"] in _WORD_ELSEWHERE
                     for w in rule["keywords"])  # fmt: skip


@cache
def _by_start() -> dict[str, tuple[str, ...]]:
    """The rules' words by their first two characters, so that a file is searched for each
    pair once and for the words only where their pair is there."""
    starts: dict[str, list[str]] = {}
    for word in sorted(_keywords()):
        starts.setdefault(word[:2], []).append(word)
    return {start: tuple(words) for start, words in starts.items()}


def _present(lowered: str) -> set[str]:
    return {word for start, words in _by_start().items() if start in lowered
            for word in words if word in lowered}  # fmt: skip


def rule_names() -> tuple[str, ...]:
    return tuple(rule.name for rule in _rules()[0])


def entropy(text: str) -> float:
    """Shannon's entropy of the text's characters, in bits a character."""
    if not text:
        return 0.0
    size = len(text)
    return -sum(n / size * math.log2(n / size) for n in Counter(text).values())


def word_like(secret: str) -> bool:
    """Whether a match reads as a name rather than as a key: each of its runs of letters and
    digits is a word in small letters of at most twelve, or a number of at most four
    digits. `lip_corner_distance_left`, a feature's name, matched Lichess's token on a real
    project's script; a key's random part mixes capitals or digits with letters, or runs
    longer."""
    runs = _RUN.findall(secret)
    return bool(runs) and all(
        (run.isalpha() and run.islower() and len(run) <= WORD)
        or (run.isdigit() and len(run) <= NUMBER)
        for run in runs
    )


def _secret(rule: _Rule, found: re.Match) -> str:
    if rule.group:
        return found.group(rule.group) or ""
    return next((part for part in found.groups() if part), found.group(0))


def _secret_span(rule: _Rule, found: re.Match) -> tuple[int, int]:
    """Where the key `_secret` takes from a match stands in the text."""
    if rule.group:
        return found.span(rule.group)
    return next((found.span(at) for at, part in enumerate(found.groups(), 1) if part),
                found.span(0))  # fmt: skip


def _is_key(rule: _Rule, secret: str, placeholders, lacks) -> bool:
    if not secret or word_like(secret):
        return False
    score = entropy(secret)
    if (rule.at_most is not None and score <= rule.at_most) or \
            (rule.below is not None and score < rule.below):  # fmt: skip
        return False
    if any(p.search(secret) for p in rule.excluded + placeholders):
        return False
    if any(not p.search(secret) for p in rule.required):
        return False
    if rule.published and hashlib.sha256(secret.encode()).hexdigest() in rule.published:
        return False
    return not any(part in secret for part in rule.lacks + lacks)


# -- a literal given to a key's name ------------------------------------------------------

#: The words a key's name ends with, and a password's.
_KEY_WORDS = (r"api[_.-]?key|apikey|api[_.-]?token|api[_.-]?secret|secret[_.-]?key"
              r"|access[_.-]?key|private[_.-]?key|auth[_.-]?key|(?:access|auth|bearer|refresh"
              r"|session|personal|github|gitlab|redcap|hf|zenodo|osf)[_.-]?token|token|secret"
              r"|client[_.-]?secret|credentials?")  # fmt: skip
_PASSWORD_WORDS = r"passw(?:or)?d|pwd|passwort|mot[_.-]?de[_.-]?passe|contrase[nñ]a"
#: What a name ends with to be a key's, or a password's.
_KEY_NAME = re.compile(r"(?i)(?:^|[_.$-])?(?:" + _KEY_WORDS + r")$")
_PASSWORD_NAME = re.compile(r"(?i)(?:" + _PASSWORD_WORDS + r")$")
#: A name, letters, digits, `_`, `.` and `-`, read whole from after anything that is not
#: part of one; which kind of name it is, is asked of it after.
_NAME = r"(?<![A-Za-z0-9_.$@/-])(?P<name>[A-Za-z0-9_.-]{2,80})"
#: How a value is given to a name: `=`, `<-`, `<<-`, `:=`, `=>`, `:`, with the name quoted
#: or in brackets as a key of a mapping (`os.environ["TOKEN"] = `, `"token": `), and the
#: value quoted in any of a language's ways.
ASSIGNED = re.compile(
    _NAME + r"[\"'`]?\]?[ \t]*(?:<<?-|:=|=>|=(?![=~])|:(?![:=]))[ \t]*(?P<raw>[rR]?)[bBuU]?"
    r"(?P<quote>[\"'`])(?P<value>[^\"'`\r\n]{4,400})(?P=quote)"
)
#: A line of a configuration file, `NAME=value` or `name: value` with nothing around it:
#: `.env`, `.Renviron`, an INI or a YAML file.
#: Its value holds no bracket and no comma, which code would: `password: null,` in a
#: JavaScript object and `PASSWORD: z.string().optional(),` in a schema are no values.
CONFIGURED = re.compile(
    r"^[ \t]*(?:export[ \t]+)?" + _NAME
    + r"[ \t]*(?:=|:(?!:))[ \t]*(?P<value>[^\s\"'`#;,()\[\]{}]{4,400})[ \t]*(?:[#;].*)?$"
)
_WORDS = re.compile(r"(?i)key|token|secret|credential|pass|pwd|mot.de|contrase")
#: What a value is when it only stands for a key: a variable of the shell, of SAS's macros
#: (`&dbpass`, round 3 of #937), a template's or the environment's, a placeholder of the
#: author's or a call that reads the key.
_STANDS_FOR = re.compile(
    r"(?i)^[\[(<]?(?:\$|&\w|%[A-Z_]+%|\{\{|<[^>]*>$|\*+$|x{3,}|\.{3}|your[_ .-]|my[_ .-]|"
    r"insert|enter|replace|change[_ .-]?me|placeholder|example|dummy|redacted|secret$|password\d*$|"
    r"passwd$|pwd$|token$|null$|none$|true$|false$|os\.|sys\.|getenv|environ|keyring|"
    r"process\.env|env\(|getpass|readline|input\(|[\^~<>=]{0,2}\d+(?:\.[\dx*]+)+$)"
)
#: A file's name or an address, which a name like `token_file` is given.
_A_FILE = re.compile(
    r"(?i)(?:^(?:\.{0,2}/|~|[a-z]:[\\/])|://|\.(?:csv|tsv|txt|json|ya?ml|toml|rds|rda|xlsx?|"
    r"parquet|feather|pkl|pickle|py|r|sh|ini|cfg|env|log|pem|key|crt|cer|p12|pfx|h5|zip|gz)$)"
)


def _key_value(value: str) -> bool:
    """Whether the value given to a key's name reads as a key."""
    return (
        len(value) >= 16
        and not any(c.isspace() for c in value)
        and any(c.isdigit() for c in value)
        and any(c.isalpha() for c in value)
        and not _A_FILE.search(value)
        and not word_like(value)
        and entropy(value) >= 3.0
    )


def _password_value(value: str) -> bool:
    """Whether the value given to a password's name reads as one: not a file, not marks
    alone, and not a folder of words, `pwd <- "data/raw"`, where `pwd` is where the script
    works (round 1 of #937)."""
    folder = ("/" in value or "\\" in value) and word_like(value)
    return len(value) >= 4 and not _A_FILE.search(value) and not folder and \
        not re.fullmatch(r"[\W_]+", value)  # fmt: skip


#: The suffixes of code, where a value without quotes is a variable's name or a call:
#: `password = args.password`. The rest, `.env`, `.Renviron`, an INI or a YAML file, a shell
#: script, a Makefile, takes it as the value itself (round 1 of #937), and so does SAS, whose
#: options are written so, `password=...;` (round 2): one on a line of its own is read, as
#: CONFIGURED reads a line, and one without quotes inside a `libname` written on one line is
#: not.
CODE_SUFFIXES = frozenset({
    ".py", ".r", ".rmd", ".qmd", ".rnw", ".ipynb", ".jl", ".m", ".do", ".ado", ".sps",
    ".sql", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".vue", ".stan", ".bug", ".jags",
    ".smk", ".nf", ".wdl", ".groovy", ".java", ".kt", ".scala", ".go", ".rs", ".rb", ".php",
    ".pl", ".lua", ".swift", ".cs", ".c", ".cc", ".cpp", ".h", ".hpp", ".ps1",
})  # fmt: skip
#: Files of code known by their whole name.
CODE_NAMES = frozenset({".rprofile", "rprofile.site", "snakefile", "_targets.r"})


#: A report's YAML header: from a `---` that opens the file, after blank lines or a
#: byte-order mark (U+FEFF, or its UTF-8 bytes as Latin-1 reads them) if any, to the next
#: `---` or `...` alone on its line; a `---` with a blank line after it is a rule. R Markdown
#: and Quarto give their parameters there, without quotes (rounds 2 and 3 of #937).
_HEADER = re.compile(r"\A(?:\N{ZERO WIDTH NO-BREAK SPACE}|\xef\xbb\xbf)?(?:[ \t]*\r?\n)*"
                     r"---[ \t]*\r?\n(?![ \t]*\r?$).*?^(?:---|\.\.\.)[ \t]*\r?$",
                     re.S | re.M)


def is_code(name: str) -> bool:
    """Whether a file, by its name, is code."""
    lowered = name.replace("\\", "/").rsplit("/", 1)[-1].lower()
    return lowered in CODE_NAMES or any(lowered.endswith(s) for s in CODE_SUFFIXES)


def _assigned(text: str, code: bool = False) -> list[tuple[int, int, str]]:
    """Each literal given to a key's name or a password's: where it starts and ends, and its
    kind. In code a value without quotes is a literal only where it is a number."""
    found = []
    for pattern in (ASSIGNED, CONFIGURED):
        for match in pattern.finditer(text):
            value = match["value"].strip()
            if _STANDS_FOR.search(value):
                continue
            if code and pattern is CONFIGURED and not value.isdigit():
                continue
            name = match["name"]
            # A raw string given to a password's name is a pattern for one, not one.
            raw = "raw" in match.groupdict() and match["raw"]
            if _PASSWORD_NAME.search(name) and not raw and _password_value(value):
                found.append((*match.span("value"), say("a password written into the file")))
            elif (said := _KEY_NAME.search(name)) and _key_value(value):
                word = said[0].lstrip("_.$-").lower()
                found.append((*match.span("value"), say("a value given to {word}", word=word)))
    return found


#: The length from which a line of a file is data, and no longer code: it is not read for a
#: literal given to a key's name. What a finding says or quotes is read however long it is: a
#: paragraph of a .docx is one line (round 1 of #1258).
DATA_LINE = 4000


def _lines(text: str, data_line: float) -> list[tuple[int, str]]:
    """The lines of `text` worth the assignment's patterns, those that name a key and are
    shorter than `data_line`, each with its offset."""
    out, offset = [], 0
    for line in text.split("\n"):
        if len(line) < data_line and _WORDS.search(line):
            # A line of a file written on Windows ends in "\r" before its "\n".
            out.append((offset, line.removesuffix("\r")))
        offset += len(line) + 1
    return out


def _scan(text: str, present: set[str] | frozenset[str], start_line: int = 1, *,
          code: bool = False,
          data_line: float = DATA_LINE) -> tuple[dict[int, str], list[tuple[int, int]]]:
    """Each key in `text`, by the rules of the words in `present`, those `text` holds
    (`_present`): the offset its finding names with its kind, and where the key itself
    stands. `start_line` and `code` as `keys_in_text` takes them, `data_line` as `_lines`."""
    _all, placeholders, lacks = _rules()
    at: dict[int, str] = {}
    spans: list[tuple[int, int]] = []
    for rule in _tried(frozenset(present)):
        for found in rule.pattern.finditer(text):
            if _is_key(rule, _secret(rule, found), placeholders, lacks):
                at.setdefault(found.start(), rule.name)
                spans.append(found.span() if rule.name in _WHOLE else _secret_span(rule, found))
    if _WORDS.search(text):
        header = _HEADER.match(text) if code and start_line == 1 else None
        configured = header.end() if header else 0
        for offset, line in _lines(text, data_line):
            for start, end, kind in _assigned(line, code and offset >= configured):
                at.setdefault(offset + start, kind)
                spans.append((offset + start, offset + end))
    return at, spans


def keys_in_text(text: str, start_line: int = 1, *, code: bool = False) -> list[tuple[int, Key]]:
    """Each key in `text`, by its offset, with its line counted from `start_line`; `code`
    where the text is a file of code (`is_code`), whose YAML header, where `text` begins the
    file with one, is read as configuration (round 2 of #937)."""
    at, _spans = _scan(text, _present(text.lower()), start_line, code=code)
    return sorted((where, Key(start_line + text.count("\n", 0, where), kind))
                  for where, kind in at.items())  # fmt: skip


# -- a key in what the tool prints ---------------------------------------------------------

#: The longest text whose keys are remembered (`_remembered`): a finding's message, context
#: or hint, which repeat from one finding to the next.
REMEMBERED = 2000
#: How far from the part of a line a finding quotes a key that stands in it may begin or end
#: (`withheld_between`): the longest are a few thousand characters.
BESIDE = 4000


# Room for some 4,000 findings: each value of a sentence is read by itself, and then the whole.
@lru_cache(maxsize=16384)
def _remembered(text: str) -> tuple[tuple[int, int], ...]:
    return _merged(text)


@lru_cache(maxsize=256)
def _around(text: str) -> tuple[tuple[int, int], ...]:
    """The same of the lines a finding quotes a part of (`withheld_between`), which are
    longer, and which the findings of one paragraph share."""
    return _merged(text)


def _merged(text: str, code: bool = False) -> tuple[tuple[int, int], ...]:
    """Where each key in `text` stands, those that overlap made one, in order. A rule whose
    word its key need not hold is tried all the same (`_WORD_ELSEWHERE`): a rule asks for its
    word anywhere in the piece of a file it reads, and a gate quotes one line of it, so that
    Twilio's `SK` and 32 hex digits, found in a script that names Twilio on another line, was
    printed whole where G3 quoted its line (round 1 of #947)."""
    _at, spans = _scan(text, _present(text.lower()) | _words_elsewhere(), code=code,
                       data_line=math.inf)  # fmt: skip
    out: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if out and start <= out[-1][1]:
            out[-1] = (out[-1][0], max(end, out[-1][1]))
        else:
            out.append((start, end))
    return tuple(out)


def _spans(text: str) -> tuple[tuple[int, int], ...]:
    return _remembered(text) if len(text) <= REMEMBERED else _merged(text)


def withheld(text: str, *, code: bool = False) -> str:
    """`text` with each key `keys_in_text` finds in it said as `WITHHELD`, the rest as it
    was: what a finding says in place of a key it would quote, since what the tool prints is
    kept in CI logs and pasted into issues (`findings.Finding`). `text` itself, unchanged,
    where it holds none, or where what it would say is the same, `password = "[key
    withheld]"` (round 2 of #947). A text withheld once is not always withheld again as it
    is: `&` before a token stands for a macro variable, and with the token withheld,
    `password = "&[key withheld]"` reads as a password's value (round 1 of #948). `code` where
    `text` is a whole file of code, as `keys_in_text` takes it: `password = args.password` is
    then left, and a key is not."""
    if not text:
        return text
    spans = _merged(text, code=True) if code else _spans(text)
    if not spans:
        return text
    out, last = [], 0
    for start, end in spans:
        out += [text[last:start], WITHHELD]
        last = end
    shown = "".join(out) + text[last:]
    return text if shown == text else shown


def withheld_between(text: str, start: int, end: int) -> str:
    """`text[start:end]`, each key of `text` that stands in it, whole or in part, said as
    `WITHHELD`: a key cut short, or parted from the name it is given to, is known for one no
    longer. It is looked for in the lines the part stands on, `BESIDE` characters or more to
    either side of it where they run so far."""
    # By whole stretches of `BESIDE`, so that the windows of one paragraph read it once.
    first = max(text.rfind("\n", 0, start) + 1, (start // BESIDE - 1) * BESIDE)
    stop = text.find("\n", end)
    last = min(len(text) if stop < 0 else stop, (end // BESIDE + 2) * BESIDE)
    out, at = [], start
    for low, high in _around(text[first:last]):
        low, high = max(low + first, start), min(high + first, end)
        if low < high:
            out += [text[at:low], WITHHELD]
            at = high
    return "".join(out) + text[at:end]


def decoded(data: bytes) -> str | None:
    """A file's bytes as text the patterns read, or None for one that is not text: UTF-16
    by its mark, else each byte as itself, since every key is ASCII; a NUL in its first
    8 KiB marks a file that is not text."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace")
    if b"\0" in data[:8192]:
        return None
    return data.decode("latin-1")


def keys_in(read, *, code: bool = False) -> list[Key]:
    """Each key in a file, read a piece at a time from the binary handle `read` gives, in
    the order of the file; none of a file that is not text. `code` as `keys_in_text` takes it."""
    found: dict[tuple[int, str], Key] = {}
    with read() as handle:
        head = handle.read(PIECE)
        text = decoded(head)
        if text is None:
            return []
        if head[:2] in (b"\xff\xfe", b"\xfe\xff"):
            text = decoded(head + handle.read())
            return [key for _at, key in keys_in_text(text, code=code)]
        line, carried = 1, ""
        while True:
            piece = carried + text
            for _where, key in keys_in_text(piece, line, code=code):
                found.setdefault((key.line, key.kind), key)
            more = handle.read(PIECE)
            if not more:
                break
            cut = max(0, len(piece) - OVERLAP)
            line += piece.count("\n", 0, cut)
            carried, text = piece[cut:], more.decode("latin-1")
    return sorted(found.values(), key=lambda key: (key.line, key.kind))


__all__ = ["ASSIGNED", "CODE_SUFFIXES", "WITHHELD", "Key", "decoded", "entropy", "is_code",
           "keys_in", "keys_in_text", "rule_names", "withheld", "withheld_between", "word_like"]
