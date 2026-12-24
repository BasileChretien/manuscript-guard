"""What a file `package` or `deposit` would send must not carry: a key, a direct identifier, a
path on the author's computer (`manuscript_guard.sent`).

No key is written whole in this file. Each is drawn at run time from its rule's own pattern
(`sample`) or put together from its parts, so that the repository holds nothing a scanner
of pushed commits would stop.
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
import random
import re
import sys
from hashlib import sha256
from pathlib import Path

import pytest
import yaml
from generated import SIGNS_AFTER, SIGNS_BEFORE
from hypothesis import given, settings
from hypothesis import strategies as st

from manuscript_guard.cli import main
from manuscript_guard.sent import keys, numbers, paths
from manuscript_guard.sent.identifiers import WEAK_SHARE, identifiers_in, named_for, plain

try:  # Python 3.11 and later
    from re import _constants as sre_constants
    from re import _parser as sre_parse
except ImportError:  # Python 3.10
    import sre_constants
    import sre_parse

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "src" / "manuscript_guard" / "data"
#: A GitHub token's prefix and body, put together only when a test runs.
GITHUB = "gh" + "p_" + "aB3dE5fG7hJ9kL1mN3pQ5rS7tU9vW1xY3zA5"
REDCAP = "9A81268476645C4E" + "5F03428B8AC3AA7B"


def _derive_module():
    spec = importlib.util.spec_from_file_location("derive_key_rules",
                                                  REPO / "tools" / "derive_key_rules.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["derive_key_rules"] = module
    spec.loader.exec_module(module)
    return module


# -- drawing a key from its rule's pattern ----------------------------------------------------

_PRINTABLE = [chr(c) for c in range(33, 127)]


def _chars(items, rng: random.Random) -> str:
    """One character of a class, drawn so that a key comes out random."""
    allowed, negate = [], False
    for op, value in items:
        if op is sre_constants.NEGATE:
            negate = True
        elif op is sre_constants.LITERAL:
            allowed.append(chr(value))
        elif op is sre_constants.RANGE:
            allowed += [chr(c) for c in range(value[0], value[1] + 1)]
        elif op is sre_constants.CATEGORY:
            name = str(value)
            if "DIGIT" in name and "NOT" not in name:
                allowed += list("0123456789")
            elif "WORD" in name and "NOT" not in name:
                allowed += list("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_")
            elif "SPACE" in name and "NOT" not in name:
                allowed.append(" ")
    if negate:
        allowed = [c for c in _PRINTABLE if c not in allowed and c not in "'\"`\\"]
    return rng.choice(allowed or ["a"])


def _draw(parsed, rng: random.Random, groups: dict, fold: bool = False) -> str:
    """A text `parsed` matches; `fold` where the pattern ignores case, which draws each
    letter in either case, as a key's random part has both."""
    out = []
    for op, value in parsed:
        if op is sre_constants.LITERAL:
            out.append(chr(value))
        elif op is sre_constants.NOT_LITERAL:
            out.append(rng.choice([c for c in "abcdefghXYZ0123456789" if c != chr(value)]))
        elif op is sre_constants.ANY:
            out.append(rng.choice("abcdefXYZ0123456789"))
        elif op is sre_constants.IN:
            char = _chars(value, rng)
            out.append(rng.choice([char.lower(), char.upper()]) if fold else char)
        elif op is sre_constants.BRANCH:
            out.append(_draw(rng.choice(value[1]), rng, groups, fold))
        elif op is sre_constants.SUBPATTERN:
            folds = fold or bool(value[1] & sre_constants.SRE_FLAG_IGNORECASE)
            text = _draw(value[-1], rng, groups, folds)
            if value[0]:
                groups[value[0]] = text
            out.append(text)
        elif op in (sre_constants.MAX_REPEAT, sre_constants.MIN_REPEAT):
            low, high, item = value
            high = low + 24 if high == sre_constants.MAXREPEAT else high
            count = rng.randint(low, max(low, high))
            out += [_draw(item, rng, groups, fold) for _ in range(count)]
        elif op is sre_constants.GROUPREF:
            out.append(groups.get(value, ""))
        elif op is sre_constants.CATEGORY:
            out.append(_chars([(op, value)], rng))
        # AT, ASSERT and ASSERT_NOT draw nothing.
    return "".join(out)


def sample(pattern: str, seed: str) -> str:
    """A text the pattern matches, drawn at random from it."""
    parsed = sre_parse.parse(pattern, 0)
    fold = bool(parsed.state.flags & sre_constants.SRE_FLAG_IGNORECASE)
    return _draw(parsed, random.Random(seed), {}, fold)


def _rules() -> list[dict]:
    return json.loads((DATA / "key_rules.json").read_text(encoding="utf-8"))["rules"]


def test_every_rule_finds_a_key_drawn_from_its_own_pattern() -> None:
    """Each of the rules taken from betterleaks, as Python reads it, finds a key drawn from
    its pattern, past its entropy floor, its exclusions and the tool's own question whether
    it reads as words: a rule broken in the translation finds nothing."""
    missed = []
    for rule in _rules():
        # A rule is tried where the file holds one of its words, as a comment would.
        said = "# " + " ".join(rule["keywords"])
        for attempt in range(60):
            drawn = sample(rule["pattern"], f"{rule['id']}-{attempt}")
            if keys.keys_in_text(f"{said}\n{drawn}\n"):
                break
        else:
            missed.append(rule["id"])
    assert missed == []


def test_a_rule_drawn_key_is_found_on_its_line_and_never_said() -> None:
    rule = next(r for r in _rules() if r["id"] == "github-pat")
    drawn = sample(rule["pattern"], "line")
    text = f"library(httr)\n\nPAT <- '{drawn}'\nGET(url)\n"
    (found,) = [key for _at, key in keys.keys_in_text(text)]
    assert found == keys.Key(3, "github-pat")


def test_the_rules_are_derived_from_the_pinned_betterleaks() -> None:
    """The data file names the commit and the digest the script pins, and holds betterleaks'
    notice beside it; ATTRIBUTION.md credits it."""
    derive = _derive_module()
    document = json.loads((DATA / "key_rules.json").read_text(encoding="utf-8"))
    assert document["source"] == derive.SOURCE
    assert (DATA / "key_rules_LICENSE.txt").read_text(encoding="utf-8") == derive.licence()
    assert "Copyright (c) 2026 Zachary Rice" in derive.licence()
    attribution = (REPO / "ATTRIBUTION.md").read_text(encoding="utf-8")
    assert "betterleaks" in attribution and derive.SOURCE["commit"] in attribution
    assert "key_rules_LICENSE.txt" in attribution


def test_the_data_holds_no_key_a_rule_would_find() -> None:
    """A provider's published example key that a rule excludes is kept as its digest, so the
    data file is nothing a scanner of pushed commits stops."""
    document = json.loads((DATA / "key_rules.json").read_text(encoding="utf-8"))
    excluded = [p for r in document["rules"] for p in r.get("not", []) + r.get("lacks", [])]
    assert keys.keys_in_text("\n".join(excluded)) == []
    assert any("not_sha256" in rule for rule in document["rules"])


def test_the_rules_are_what_the_script_derives_from_betterleaks() -> None:
    """With the pinned file at hand, named in MANUSCRIPT_GUARD_BETTERLEAKS: the committed data
    is the script's output, byte for byte. The script reads TOML with `tomllib`, which Python
    has from 3.11 on."""
    source = os.environ.get("MANUSCRIPT_GUARD_BETTERLEAKS")
    if not source:
        pytest.skip("MANUSCRIPT_GUARD_BETTERLEAKS does not name a copy of betterleaks.toml")
    pytest.importorskip("tomllib")
    derive = _derive_module()
    document, _left = derive.derive(derive.read_source(Path(source)))
    assert derive.render(document).encode("utf-8") == (DATA / "key_rules.json").read_bytes()


@pytest.mark.parametrize(("re2", "python"), [
    ("ab(?i)cd", "ab(?i:cd)"),
    ("(x(?i)y)z", "(x(?i:y))z"),
    (r"a\z", r"a\Z"),
    (r"[[a]", r"[\[a]"),
    # A `-` that ends a range is written `\-`, so that Python reads that range and no
    # doubled `-`; a doubled `-` whose first is no range's operator keeps its first escaped.
    (r"[!--]", r"[!-\-]"),
    (r"[!---]", r"[!-\--]"),
    (r"[a--b]", r"[a-\-b]"),
    (r"[--x]", r"[\--x]"),
    (r"[a-c--e]", r"[a-c\--e]"),
    # RE2's ASCII classes inside a class, as its syntax gives them (Airtable's rule).
    (r"pat[[:alnum:]]{14}", r"pat[0-9A-Za-z]{14}"),
    (r"[[:xdigit:]_-]", r"[0-9A-Fa-f_-]"),
    (r"[^[:space:][:punct:]]", r"[^\t\n\v\f\r !-/:-@\[-`{-~]"),
    (r"[[:a]", r"[\[:a]"),
    # A `[` that ends a range is one character to RE2, and a named class starts no range.
    (r"[!-[:digit:]]", r"[!-\[:digit:]]"),
    (r"[!-\x41-[:digit:]]", r"[!-\x41-0-9]"),
    # Nor does a class escape; a `-` after either is written so that Python starts none
    # from the last member it writes (round 2 of #951).
    (r"[[:digit:]-a]", r"[0-9\-a]"),
    (r"[[:word:]-a]", r"[0-9A-Za-z_\-a]"),
    (r"[[:blank:]-~]", r"[\t \-~]"),
    (r"[\d-[:digit:]]", r"[\d\-0-9]"),
    (r"[\p{Greek}-a]", r"[\p{Greek}\-a]"),
    # A negated class alone is its complement (round 1 of #951).
    (r"[[:^alpha:]]", r"[^A-Za-z]"),
    (r"[^[:^digit:]]", r"[0-9]"),
])  # fmt: skip
def test_an_re2_pattern_is_written_as_python_reads_it(re2: str, python: str) -> None:
    assert _derive_module().python_pattern(re2) == python


def test_a_range_that_ends_in_a_dash_reads_as_go_reads_it() -> None:
    """RE2's `[!--]` is the range from `!` to `-`, `"` and `,` inside it; written `[!\\--]`
    it was the two characters (round 3 of #951)."""
    written = re.compile(_derive_module().python_pattern(r"[!--]"), re.ASCII)
    assert all(written.fullmatch(c) for c in '!",-') and not written.fullmatch(".")


def test_a_class_python_cannot_write_is_refused() -> None:
    """RE2's negated ASCII class beside other members of a class has no form in a Python
    class, and an unknown name is RE2's error: `python_pattern` refuses either, and
    `read_filter` refuses a filter that holds either (round 1 of #951). That the rule is
    then left out is held by the test below, where Python has `tomllib`."""
    derive = _derive_module()
    for re2 in (r"[x[:^digit:]]", r"[[:^alpha:]x]", r"[[:nonesuch:]]", r"[[:^nonesuch:]]"):
        with pytest.raises(ValueError, match="ASCII class"):
            derive.python_pattern(re2)
    # A filter holding either is one the script cannot read; one without is read.
    assert [derive.read_filter(_filter_holding(held)) for held in UNWRITTEN] == [None, None]
    assert derive.read_filter(_filter_holding("[x[:digit:]]")) == {"only": ["[x0-9]"]}


#: RE2's classes Python cannot write, one of each kind: a negated ASCII class beside another
#: member, and a name RE2 does not know.
UNWRITTEN = ("[x[:^digit:]]", "[[:nonesuch:]]")


def _filter_holding(held: str) -> str:
    """A rule's filter whose pattern holds the class `held`."""
    return f"""!matchesAny({'finding["secret"]'}, [`{held}`])"""


def test_a_rule_python_cannot_write_is_left_out() -> None:
    """`derive` leaves out a rule whose own pattern `python_pattern` refuses, naming why, and
    one whose filter `read_filter` refuses, and refuses a global filter that holds one, for
    each kind of class (round 1 of #951 and of #952). It reads TOML with `tomllib`, which
    Python has from 3.11 on; the script runs where the pinned file is derived, not in the
    package."""
    pytest.importorskip("tomllib")
    derive = _derive_module()
    for held in UNWRITTEN:
        refused = _filter_holding(held)
        rule = "\n".join(["[[rules]]", 'id = "made-up"', 'confidence = "high"',
                          "regex = '''tok_[a-z0-9]{24}'''", f"filter = '''{refused}'''", ""])
        document, left = derive.derive(rule)
        assert document["rules"] == []
        assert left == ["made-up: its filter decides by more than this script reads"]
        with pytest.raises(SystemExit, match="global filter"):
            derive.derive(f"filter = '''{refused}'''\n{rule}")
        # A rule whose own pattern holds the class is left out, and the reason names it.
        own = "\n".join(["[[rules]]", 'id = "made-up"', 'confidence = "high"',
                         f"regex = '''tok_{held}{{24}}'''", ""])
        document, left = derive.derive(own)
        assert document["rules"] == [] and len(left) == 1
        assert left[0].startswith("made-up: ") and "ASCII class" in left[0]


def test_no_rule_holds_an_ascii_class_python_reads_as_letters() -> None:
    """`[[:alnum:]]` written for Python as `[\\[:alnum:]]` matched one of seven characters,
    and Airtable's rule found no token of Airtable's (betterleaks writes it so)."""
    assert not [rule["id"] for rule in _rules()
                if re.search(r"\\\[:\^?[a-z]+:\]", rule["pattern"])]  # fmt: skip


def test_a_token_in_airtable_s_shape_is_found_and_withheld() -> None:
    """Airtable's personal access token: `pat`, 14 letters or digits, a point and 64 hex
    digits. Built from parts, never written whole."""
    token = "pat" + "Ab3dE5gH7jK9mN" + "." + "0123456789abcdef"[::-1] * 4
    found = keys.keys_in_text(f"# airtable\nAIRTABLE <- '{token}'\n")
    assert "airtable-personnal-access-token" in {key.kind for _at, key in found}
    assert keys.withheld(f"base = '{token}'") == f"base = '{WITHHELD}'"


# -- a literal given to a key's name -------------------------------------------------------


@pytest.mark.parametrize(("text", "kind"), [
    (f'redcap_read(redcap_uri = url, token = "{REDCAP}")', "a value given to token"),
    (f"REDCAP_TOKEN={REDCAP}", "a value given to redcap_token"),
    (f'Sys.setenv(NCBI_API_KEY = "{REDCAP.lower()}")', "a value given to api_key"),
    (f'os.environ["ZENODO_TOKEN"] = "{REDCAP}"', "a value given to zenodo_token"),
    (f'  "client_secret": "{REDCAP}",', "a value given to client_secret"),
    ('con <- dbConnect(Postgres(), password = "hunter22")', "a password written into the file"),
    # Measured: the password of an encrypted workbook of patient data, in an R script.
    ('df <- xl.read.file("cohort.xlsx", password = "ward7cohort")',
     "a password written into the file"),
    ("PGPASSWORD=correcthorse", "a password written into the file"),
    (f"key <- '{GITHUB}'", "github-pat"),
])  # fmt: skip
def test_a_key_or_a_password_given_to_a_name_is_found(text: str, kind: str) -> None:
    assert [key.kind for _at, key in keys.keys_in_text(text)] == [kind]


@pytest.mark.parametrize("text", [
    'key <- Sys.getenv("OPENAI_API_KEY")',
    'token = os.environ["GH_TOKEN"]',
    'api_key = "your_api_key_here"',
    'password = "***"',
    "password: ${DB_PASSWORD}",
    'token_file = "data/tokens2024.csv"',
    'tokenizer = "bert-base-uncased-2024"',
    'max_tokens = "4096"',
    'secret_name = "study-key-v2"',
    "lip_corner_distance_left = df['x']",
    'password = getpass("Password: ")',
    # Measured on the tracked files of 73 real projects: an npm package's name and its version,
    # and a pattern for a password in a raw string.
    '"@inquirer/password": "^4.0.23",', 'password = r"(?P<pw>[^@:/]+)"',
    "  password: null,", "  DATACITE_PASSWORD: z.string().min(1).optional(),",
    'logger.info({ password: "[redacted]" })',
    "AWS_ACCESS_KEY_ID=AKIA" + "IOSFODNN7EXAMPLE",
    # Round 1 of #937: `pwd` names a folder as often as a password.
    'pwd <- "data/raw"', 'out_pwd = "results/figures/2024"',
    'password = "secrets/vault"',  # a limit
    # Round 3: a SAS macro variable, how SAS keeps a password out of the script.
    "   password=&dbpass;", 'libname db odbc dsn=prod password="&dbpass";',
    # Round 4, limits: what opens with `&` is taken for one, and these SAS forms are not read.
    'password = "&Tr0ub4dor9"', "DB_PASSWORD=&k9Lm2xQ", "   pw=hunter22;",
    'password = "&9Tr0ub4dor"', 'password = "&_Tr0ub4dor"',
    "libname db odbc dsn=prod password=hunter22;",
    "%let db_password=Hunter2024;\n   password=&db_password;\n",
])  # fmt: skip
def test_what_stands_for_a_key_or_is_no_key_is_not_found(text: str) -> None:
    for code in (False, True):  # in a file of configuration and in a file of code
        assert keys.keys_in_text(text, code=code) == []


@pytest.mark.parametrize("text", [
    "password = args.password", "password = cfg.db_password", "    password=db_password",
    "PASSWORD = settings.PASSWORD", "con.password = pw_from_vault",
    # Configuration inside a string of code is read as code (a limit, round 3 of #937).
    'CONFIG = """\npassword=hunter22\n"""', "conf = <<~EOS\n  password: hunter22\nEOS\n",
    f'CONFIG = """\napi_key={REDCAP}\n"""',
])  # fmt: skip
def test_a_name_given_to_a_password_in_code_is_no_password(text: str) -> None:
    """In code a value without quotes is a variable's name; in a `.env` file it is the value
    itself (round 1 of #937)."""
    assert keys.keys_in_text(text, code=True) == []
    assert keys.keys_in_text(text, code=False)  # the same text in a file of configuration
    for literal in ('password = "hunter22"', "    password = 20241231"):
        assert [k.kind for _at, k in keys.keys_in_text(literal, code=True)] == [
            "a password written into the file"]


@pytest.mark.parametrize(("name", "code"), [
    ("analysis/run.py", True), ("analysis/model.R", True), ("analysis/report.qmd", True),
    ("figures/plot.js", True), (".Rprofile", True), (".env", False), (".Renviron", False),
    ("config.yaml", False), ("analysis/run.sh", False), ("Dockerfile", False),
    # SAS writes an option's value without quotes: `password=...;` (round 2 of #937).
    ("analysis/extract.sas", False),
])  # fmt: skip
def test_code_is_told_from_configuration_by_its_name(name: str, code: bool) -> None:
    assert keys.is_code(name) is code


def test_a_reports_yaml_header_is_read_as_configuration() -> None:
    """A parameterised report's header gives its values without quotes; its chunks are code
    (round 2 of #937)."""
    report = (f"---\ntitle: Cohort\nparams:\n  password: ward7cohort\n  api_key: {REDCAP}\n"
              "---\n\n```{r}\npassword = params$password\n```\n")  # fmt: skip
    expected = [(4, "a password written into the file"), (5, "a value given to api_key")]
    code = keys.is_code("analysis/report.Rmd")
    assert [(k.line, k.kind) for _at, k in keys.keys_in_text(report, code=code)] == expected
    found = keys.keys_in(lambda: io.BytesIO(report.encode()), code=code)
    assert [(k.line, k.kind) for k in found] == expected
    # After blank lines, or a byte-order mark, as rmarkdown takes it (round 3).
    for opened in ("\n\n" + report, "\r\n" + report.replace("\n", "\r\n")):
        assert [k.line for _at, k in keys.keys_in_text(opened, code=True)] == [
            line + opened.count("\n", 0, opened.index("---")) for line in (4, 5)]
    marked = keys.keys_in(lambda: io.BytesIO(chr(0xFEFF).encode() + report.encode()), code=True)
    assert [(k.line, k.kind) for k in marked] == expected
    # A header is a file's first lines only, a chunk's own `---` opens none, and a `---`
    # with a blank line after it is a rule.
    later = "x <- 1\n---\npassword: ward7cohort\n---\n"
    assert keys.keys_in_text(later, code=True) == []
    rule = "---\n\npassword = params$password\n---\n"
    assert keys.keys_in_text(rule, code=True) == []
    for sas in ("    password=hunter22;", 'libname db odbc dsn=prod password="hunter22";'):
        assert keys.keys_in_text(sas, code=keys.is_code("a.sas"))


def test_a_private_key_across_lines_and_a_cut_between_pieces_is_found(monkeypatch) -> None:
    body = "MIIEowIBAAKCAQEA" + "x9Yz8Wv7Ut6Sr5Qp" * 6
    text = "a = 1\n" * 50 + "-----BEGIN RSA PRIVATE KEY-----\n" + body + "\n-----END RSA " \
        "PRIVATE KEY-----\n"  # fmt: skip
    monkeypatch.setattr(keys, "PIECE", 64)
    monkeypatch.setattr(keys, "OVERLAP", 200)
    found = keys.keys_in(lambda: io.BytesIO(text.encode()))
    assert found == [keys.Key(51, "private-key")]


def test_a_file_that_is_not_text_is_not_read() -> None:
    assert keys.keys_in(lambda: io.BytesIO(b"\x89PNG\0\0" + GITHUB.encode())) == []


# -- a key in what a finding says ----------------------------------------------------------

WITHHELD = keys.WITHHELD


@pytest.mark.parametrize(("text", "shown"), [
    (f"key <- '{GITHUB}'", f"key <- '{WITHHELD}'"),
    (f'redcap_read(redcap_uri = url, token = "{REDCAP}")',
     f'redcap_read(redcap_uri = url, token = "{WITHHELD}")'),
    ("PGPASSWORD=correcthorse", f"PGPASSWORD={WITHHELD}"),
    (f"plt.title('n=1452'); auth = '{GITHUB}'; password = 'ward7cohort' # 2024",
     f"plt.title('n=1452'); auth = '{WITHHELD}'; password = '{WITHHELD}' # 2024"),
    (f'  "client_secret": "{REDCAP}",\n  "api_key": "{REDCAP.lower()}"',
     f'  "client_secret": "{WITHHELD}",\n  "api_key": "{WITHHELD}"'),
])  # fmt: skip
def test_a_key_is_withheld_where_it_stands_and_nothing_else(text: str, shown: str) -> None:
    """Each key, by its shape or by its name, is said as `[key withheld]`, and only the key:
    its name, its quotes and the rest of the line stay. Withheld again, it is as it was."""
    assert keys.withheld(text) == shown
    assert keys.withheld(shown) == shown


@pytest.mark.parametrize("text", [
    "", "'1452' is written into text that the figure draws",
    'token = os.environ["GH_TOKEN"]', 'password = "***"', "a key of the table, 'key_1'",
    "x" * (keys.REMEMBERED + 1),
])  # fmt: skip
def test_a_text_with_no_key_is_given_back_as_it_was(text: str) -> None:
    assert keys.withheld(text) is text


def test_a_long_text_is_read_whole_and_not_remembered() -> None:
    text = "a" * keys.REMEMBERED + f"\nauth = '{GITHUB}'\n"
    keys._remembered.cache_clear()
    assert keys.withheld(text) == "a" * keys.REMEMBERED + f"\nauth = '{WITHHELD}'\n"
    assert keys._remembered.cache_info().currsize == 0


def _keys_drawn() -> list[tuple[str, str, str, str]]:
    """For each rule, by its id: a text drawn from its pattern, what the rule matches of it and
    the key. A draw is one the rule takes for a key in it alone: curl's rules otherwise begin
    their match at the word on a line before it."""
    rules, placeholders, lacks = keys._rules()
    by_name = {rule.name: rule for rule in rules}
    out = []
    for rule in _rules():
        compiled = by_name[rule["id"]]
        for attempt in range(300):
            drawn = sample(rule["pattern"], f"{rule['id']}-{attempt}")
            found = compiled.pattern.search(drawn)
            secret = found and keys._secret(compiled, found)
            if secret and keys._is_key(compiled, secret, placeholders, lacks):
                out.append((rule["id"], drawn, found[0].strip(), secret))
                break
    return out


def test_every_rule_s_key_is_withheld_whole() -> None:
    """The key each rule finds, drawn from its pattern as above, is gone from a finding's text
    once withheld, none of it left beside the mark, with none of the rule's words beside it:
    a gate quotes one line, and the word may stand on another (round 1 of #947)."""
    drawn = _keys_drawn()
    assert [name for name, *_ in drawn] == [rule["id"] for rule in _rules()]
    left = []
    for name, text, _matched, secret in drawn:
        shown = keys.withheld(text)
        if secret in shown or WITHHELD not in shown:
            left.append(name)
    assert left == []


def test_every_rule_s_key_is_withheld_beside_any_sign() -> None:
    """In a sentence a key stands before a full stop, a bracket or the `_` of emphasis, where
    betterleaks, which reads code, ends 129 of its rules at a quotation mark, a space or the
    like. Three stay as they are, for a command line and an address: `curl -u name:password`,
    a header given to `curl`, and a Sidekiq address, that a space or a sign of its own ends."""
    left = set()
    for name, _text, matched, secret in _keys_drawn():
        pieces = {secret[at : at + 8] for at in range(max(1, len(secret) - 7))}
        for at, after in enumerate(SIGNS_AFTER):
            before = SIGNS_BEFORE[at % len(SIGNS_BEFORE)]
            shown = keys.withheld(f"see {before}{matched}{after} here")
            if WITHHELD not in shown or any(piece in shown for piece in pieces):
                left.add(name)
    assert left == {"curl-auth-header", "curl-auth-user", "sidekiq-sensitive-url"}


def _without_a_word(pattern, words: list[str], before: set[str]) -> set[str]:
    """What a match of `pattern`, parsed, may end on, in lower case, where it holds none of
    `words` yet: `""` after a character that may be any; no text at all where each match
    holds one."""
    code, ends = sre_constants, before
    for op, value in pattern:
        if op is code.SUBPATTERN:
            ends = _without_a_word(value[3], words, ends)
        elif op is code.BRANCH:
            ends = set().union(*(_without_a_word(one, words, ends) for one in value[1]))
        elif op is code.LITERAL:
            ends = {one + chr(value).lower() for one in ends}
        elif op in (code.MAX_REPEAT, code.MIN_REPEAT):
            least, most, item = value
            once = _without_a_word(item, words, ends) if ends else set()
            if (least, most) == (0, 1):
                ends = ends | once
            elif (least, most) == (1, 1) or not once:
                ends = once if least else ends
            else:
                ends = {""}
        elif op is code.IN and len(value) <= 4 and all(one is code.LITERAL for one, _ in value):
            ends = {one + chr(sign).lower() for one in ends for _, sign in value}
        elif op not in (code.AT, code.ASSERT, code.ASSERT_NOT):
            ends = {""} if ends else set()
        ends = {one[-40:] for one in ends if not any(word in one for word in words)}
    return ends


def test_the_rules_whose_key_need_not_hold_their_word_are_named() -> None:
    """A rule is tried on a text that holds one of its words, and a finding quotes one line:
    the rules whose key may stand on a line without one are tried on every text the tool
    prints, and any other's key brings its word with it."""
    may = set()
    for rule in _rules():
        if _without_a_word(sre_parse.parse(rule["pattern"]), rule["keywords"], {""}):
            may.add(rule["id"])
    assert may == keys._WORD_ELSEWHERE


def test_a_finding_withholds_a_key_in_all_it_says_and_keeps_its_key() -> None:
    """Message, context, hint and subject; the key made from the context is the one the line
    gave it, and stays so when the finding is copied with another severity; a note on what
    was read still knows its subject (`Notice`)."""
    from dataclasses import replace

    from manuscript_guard import keys as finding_keys
    from manuscript_guard.findings import WARN, Finding, Report

    line = f"plt.title('n=1452', loc=AUTH := '{GITHUB}')"
    shown = line.replace(GITHUB, WITHHELD)
    found = Finding("G3", "figure-source-text-number", f"'1452' is drawn: {line}",
                    path=Path("figures/forest.py"), line=9, context=line, hint=line)  # fmt: skip
    assert (found.message, found.context, found.hint) == (f"'1452' is drawn: {shown}", shown,
                                                          shown)  # fmt: skip
    before = finding_keys.key(finding_keys.Keyed(
        "G3", "figure-source-text-number", None, context=line,
        paths=finding_keys.paths_of(Path("figures/forest.py"))))  # fmt: skip
    assert found.key == before == replace(found, severity=WARN).key
    printed = Report((found,)).render() + Report((found,)).to_json()
    assert GITHUB[4:] not in printed and WITHHELD in printed

    named = Finding("G14", "code-name-in-prose", "a name", subject=GITHUB)
    told_apart = f"{WITHHELD} ~{sha256(GITHUB.encode()).hexdigest()[:12]}"
    assert named.subject == replace(named, severity=WARN).subject == told_apart
    # A subject withheld as a password's value is withheld again as it is (round 2 of #947).
    assigned = Finding("G14", "code-name-in-prose", "a name", subject='password = "hunter22"')
    assert replace(assigned, severity=WARN).key == assigned.key
    assert assigned.subject.count("~") == 1
    # A copy keeps the subject as it was withheld, though a second reading would take
    # `&[key withheld]` for a password's value (round 1 of #948); a subject given anew is
    # withheld.
    signed = Finding("G14", "code-name-in-prose", "a name", subject=f'password = "&{GITHUB}"')
    copied = replace(signed, severity=WARN)
    assert (copied.subject, copied.key) == (signed.subject, signed.key)
    assert signed.subject.count("~") == 1 and GITHUB[4:] not in signed.subject
    assert GITHUB[4:-1] not in replace(signed, subject=GITHUB[:-1] + "C").subject
    # Tokens that differ only in their letters' case keep two keys; spaces alone make none,
    # as they make none for a subject that holds no key.
    assert Finding("G14", "code-name-in-prose", "a name", subject=GITHUB.swapcase()).key != (
        named.key)
    spaced = [Finding("G14", "code-name-in-prose", "a name", subject=f'api_key{gap}"{GITHUB}"')
              for gap in (" = ", "  =  ", " =" + chr(10) + " ")]  # fmt: skip
    assert len({finding.key for finding in spaced}) == 1
    # Nothing else is folded: a `|` and a `/`, or a letter's width, keep two keys (round 2);
    # an accent typed apart from its letter makes no other key (round 3).
    told = [Finding("G14", "code-name-in-prose", "a name", subject=f'password = "{said}"')
            for said in ("a|b9x", "a/b9x", "a" + chr(0xFF5C) + "b9x", "caf" + chr(0xE9) + "x1",
                         "cafe" + chr(0x301) + "x1")]  # fmt: skip
    assert len({finding.key for finding in told}) == 4 and told[3].key == told[4].key
    assert GITHUB[4:] not in named.key
    # Two tokens with no sentence keep two keys, as they did before either was withheld.
    other = Finding("G14", "code-name-in-prose", "a name", subject=GITHUB[:-1] + "B")
    assert other.key != named.key
    note = finding_keys.Notice(f"read with {line}", "figures/forest.py")
    told = Finding("audit", "audit-note", note)
    assert isinstance(told.message, finding_keys.Notice)
    assert (told.message, told.message.subject) == (f"read with {shown}", "figures/forest.py")
    plain = finding_keys.Notice("nothing to withhold", "a part")
    assert Finding("audit", "audit-note", plain).message is plain


def test_a_finding_is_read_with_every_rule_and_as_configuration() -> None:
    """Twilio's key, whose rule asks for a word the quoted line lacks, is withheld (round 1
    of #947); and a variable given to a key's name without quotes, which a file of code is
    not found to hold, is withheld in a finding (DESIGN.md, Known gaps)."""
    twilio = "SK" + "0123456789abcdef"[::-1] + "0123456789abcdef"
    line = f"client = Client(sid, '{twilio}')"
    found = keys.keys_in_text("# twilio" + chr(10) + line)
    assert [key.kind for _at, key in found] == ["twilio-api-key"]
    assert keys.withheld(line) == f"client = Client(sid, '{WITHHELD}')"
    named = "token = tokenizer2.encode"
    assert keys.keys_in_text(named, code=True) == []
    assert keys.withheld(named) == f"token = {WITHHELD}"
    # A rule whose word its key need not hold withholds a value that names no provider
    # (rounds 2 of #947 and 1 of #948): Twilio's, and Vault's.
    assert keys.withheld(f"see {twilio} here") == f"see {WITHHELD} here"
    vault = "s." + "a1b2c3d4e5f6" + "g7h8i9j0k1l2"
    assert keys.withheld(f"see {vault} here") == f"see {WITHHELD} here"


def test_a_text_withheld_again_may_lose_the_sign_before_the_mark() -> None:
    """`&` before a token stands for a macro variable, so a password's value that opens so is
    withheld as the token alone; read again, `&[key withheld]` is a password's value, and a
    finding copied says the mark without the sign. Its key does not move (DESIGN.md, Known
    gaps; round 1 of #948)."""
    from dataclasses import replace

    from manuscript_guard.findings import WARN, Finding

    line = f'password = "&{GITHUB}"'
    said = Finding("G3", "figure-source-text-number", f"drawn: {line}", context=line)
    assert said.context == f'password = "&{WITHHELD}"'
    copied = replace(said, severity=WARN)
    assert copied.context == f'password = "{WITHHELD}"'
    assert copied.key == said.key


def test_a_key_cut_where_a_context_ends_is_withheld() -> None:
    """A gate that quotes a line or a window of the text cuts it (G3 a line at 160
    characters), and what is left of a key the cut runs through, at either end, no longer
    reads as one: the cut looks for it in the whole line (`tests/test_cuts.py`)."""
    from manuscript_guard.findings import cut

    line = "plt.title('" + "word " * 22 + f"', loc=AUTH := '{GITHUB}')"
    assert GITHUB not in line[:160] and GITHUB[:10] in line[:160]
    assert keys.withheld(line[:160]) == line[:160]
    assert cut(line, 160) == line[: line.index(GITHUB)] + WITHHELD
    window = f"auth {GITHUB} and the name run_id_7 after it"
    assert keys.withheld(window[18:]) == window[18:]
    assert cut(window, start=18) == f"{WITHHELD} and the name run_id_7 after it"


# -- held over generated scripts -----------------------------------------------------------

#: Lines of code with no key in them, in the languages a project's scripts are written in.
LINES = [
    "x <- read.csv(here::here('data', 'reports.csv'))", "import pandas as pd",
    "model <- glm(y ~ x, family = binomial)", "df = df[df['age'] >= 18]",
    "key <- Sys.getenv('OPENAI_API_KEY')", "token = os.environ['TOKEN']",
    "# the password is read from the keyring", "n_tokens = len(text.split())",
    "set.seed(20261202)", "em.value('n_reports', len(df))", "",
]  # fmt: skip
CODE = st.sampled_from(LINES)


def _planted(seed: int) -> list[tuple[str, str]]:
    """A line with a key of each family, and the key: one by its own shape, one given to a
    key's name, one a password."""
    rng = random.Random(seed)
    body = "".join(rng.choice("ABCDEF0123456789") for _ in range(32))
    drawn = sample(next(r for r in _rules() if r["id"] == "github-pat")["pattern"], str(seed))
    word = "pw" + body[:10].lower()
    return [(f"auth <- '{drawn.strip()}'", drawn.strip()),
            (f'redcap_read(token = "{body}")', body), (f'password = "{word}"', word)]


def _holds(code: list[str], places: list[int], crlf: bool, seed: int, read) -> bool:
    """Whether `read` finds the three keys planted at `places` among the lines of `code`,
    each on its line, and says none of them."""
    lines, planted = list(code), _planted(seed)
    at = []
    for place, (line, _secret) in zip(sorted(places), planted, strict=True):
        lines.insert(min(place, len(lines)), line)
    for line, _secret in planted:
        at.append(lines.index(line) + 1)
    found = [key for _at, key in read(("\r\n" if crlf else "\n").join(lines) + "\n")]
    return sorted(key.line for key in found) == sorted(at) and \
        not any(secret in key.kind for key in found for _line, secret in planted)  # fmt: skip


@settings(max_examples=60, deadline=None, derandomize=True)
@given(st.lists(CODE, max_size=20), st.lists(st.integers(0, 20), min_size=3, max_size=3),
       st.booleans(), st.integers(0, 10**6))
def test_keys_among_any_lines_are_found_on_their_lines_and_said_without_themselves(
    code, places, crlf, seed
) -> None:
    assert _holds(code, places, crlf, seed, keys.keys_in_text)


def _off_by_a_line(text: str):
    return [(at, keys.Key(key.line + 1, key.kind)) for at, key in keys.keys_in_text(text)]


def _crlf_unread(text: str):
    return keys.keys_in_text(text) if "\r\n" not in text else [
        (at, key) for at, key in keys.keys_in_text(text) if not key.kind.startswith("a ")]


def _shapes_only(text: str):
    return [(at, key) for at, key in keys.keys_in_text(text) if not key.kind.startswith("a ")]


@pytest.mark.parametrize("broken", [_off_by_a_line, _crlf_unread, _shapes_only])
def test_a_broken_reader_fails_the_property_under_a_dozen_seeds(broken) -> None:
    """The property catches a reader that counts lines wrong, that misses a key on a line a
    Windows editor ended, or that knows keys only by their shape, whatever the draws."""
    for seed in range(12):
        rng = random.Random(seed)
        draws = [([rng.choice(LINES) for _ in range(rng.randint(0, 20))],
                  [rng.randint(0, 20) for _ in range(3)], rng.random() < 0.5,
                  rng.randint(0, 10**6)) for _ in range(30)]  # fmt: skip
        assert not all(_holds(*draw, broken) for draw in draws), seed


@settings(max_examples=60, deadline=None, derandomize=True)
@given(st.lists(CODE, max_size=30))
def test_lines_with_no_key_give_nothing(lines) -> None:
    assert keys.keys_in_text("\n".join(lines)) == []


# -- paths on the author's computer -------------------------------------------------------


@pytest.mark.parametrize("line", [
    'setwd("C:/Users/jane/study")', 'read.csv("/home/jane/data.csv")',
    "# made on /Users/jane/Desktop", 'p = r"D:\\Imigue_data"', 'setwd("~/project")',
    'open("\\\\\\\\server\\\\share\\\\f.csv")', "df <- read_excel('C:\\\\Users\\\\JD\\\\x.xlsx')",
])  # fmt: skip
def test_a_path_on_the_authors_computer_is_found(line: str) -> None:
    assert paths.paths_in(f"x <- 1\n{line}\n") == paths.Paths(1, 2)


@pytest.mark.parametrize("line", [
    'rscript <- "C:/Program Files/R/R-4.5.0/bin/Rscript.exe"', 'x = "x:\\\\n  y"',
    '"  | ^E:\\s*$ "', 'url = "https://example.org/home/jane/x"', "# see /home/user/project",
    'path <- "/Users/<you>/x"', "library(here)", 'here::here("data", "x.csv")',
    # Round 1 of #937: the homes a container gives everyone (rocker's, Binder's) and the
    # folder every Mac shares.
    "WORKDIR /home/rstudio/project", "cd /home/jovyan/work", "x <- '/Users/Shared/a.csv'",
])  # fmt: skip
def test_a_system_folder_a_placeholder_or_an_address_is_no_path_of_the_author(line: str) -> None:
    assert paths.paths_in(line) is None


# -- values shaped like a direct identifier ------------------------------------------------


@pytest.mark.parametrize(("value", "kind"), [
    ("529.982.247-25", "Brazilian CPF"), ("756.9217.0769.85", "Swiss AHV number"),
    ("4111 1111 1111 1111", "card number"), ("85.07.30-033.28", "Belgian national number"),
])  # fmt: skip
def test_a_strong_kind_is_found_by_its_published_example(value: str, kind: str) -> None:
    assert numbers.strong_in(f"seen; {value}") == {kind}


#: The numbers whose check one value in ten to thirty-one passes, on a shape other values
#: share: a date and four digits, as a time stamp is written; eight digits and a letter, as a
#: sample's code is; eighteen digits, as a post's or a record's identifier is.
_SHARED_SHAPES = [
    ("811218-9876", "Swedish personal number"), ("131052-308T", "Finnish personal identity code"),
    ("12345678Z", "Spanish DNI or NIE"), ("11010519491231002X", "Chinese resident identity number"),
]  # fmt: skip


@pytest.mark.parametrize(("value", "kind"), [
    ("943 476 5919", "NHS number"), ("111222333", "Dutch BSN"), ("8.8.8.8", "IP address"),
    ("2001:4860:4860::8888", "IP address"), ("123-45-6789", "US Social Security number"),
    *_SHARED_SHAPES,
])  # fmt: skip
def test_a_weak_kind_is_a_whole_cell(value: str, kind: str) -> None:
    assert numbers.weak_of(value) == kind


@pytest.mark.parametrize("value", [value for value, _kind in _SHARED_SHAPES] + [
    # Round 1 of #937: a record's identifier and time stamps, which passed by chance.
    "123456202001151230", "20240115-1432", "150124-1432",
])  # fmt: skip
def test_a_number_of_a_shape_other_values_share_is_not_said_from_one_value(value: str) -> None:
    assert numbers.strong_in(f"seen; {value}") == set()


def test_a_column_of_time_stamps_or_long_identifiers_is_nobody() -> None:
    """One time stamp in ten passes the Swedish check, and one long identifier in some
    hundreds the Chinese date and check: neither column is said (round 1 of #937)."""
    stamps = [f"2024{month:02d}{day:02d}-{hour:02d}{minute:02d}" for month in (1, 6, 11)
              for day in (3, 17, 28) for hour in (8, 13, 21) for minute in range(0, 60, 7)]
    draw = random.Random(937)
    posts = [str(draw.randrange(10**17, 10**18)) for _ in range(2000)]
    assert sum(numbers.swedish(s) for s in stamps) > 0
    assert _table("stamp\n" + "\n".join(stamps) + "\n") == []
    assert _table("post_id\n" + "\n".join(posts) + "\n") == []


def test_a_column_of_numbers_of_a_shared_shape_is_said() -> None:
    for value, kind in _SHARED_SHAPES:
        assert [c.said() for c in _table(f"number\n{value}\n{value}\n")] == [
            f"column 'number': {kind}, 2 values"]


@pytest.mark.parametrize("value", [
    "0000-0002-7483-2489", "192.168.1.1", "10.0.0.7", "1.2.3", "943 476 5918", "2026-12-02",
    "000-12-3456", "x@example.com", "4111 1111 1111 1112",
    # Measured on 1,497 CSV files of real projects: estimates written with a decimal comma,
    # an ISBN's prefix and an InChI, whose digits passed a check of 97.
    "-0,750653963386134", "0,846888708777009", "13,08522575297", "978-91-979039",
    "InChI=1S/C15H23NS/c1-3-9-15(10-4-1,14-8-7-13-17-14)16-11-5-2-6-12-16/h3-8,13H,1-2,9-12H2",
])  # fmt: skip
def test_an_orcid_a_private_address_or_a_failed_check_is_nobody(value: str) -> None:
    assert not numbers.strong_in(value) and numbers.weak_of(value) is None
    assert numbers.email(value) == 0


def test_a_french_nir_is_found_by_its_key_of_97() -> None:
    body = "2850578006084"
    nir = f"{body}{97 - int(body) % 97:02d}"
    assert numbers.nir(nir) and numbers.strong_in(f"NIR {nir}") == {"French NIR"}
    assert not numbers.nir(f"{body}{(97 - int(body) % 97 + 1) % 97:02d}")


@pytest.mark.parametrize(("name", "kind"), [
    ("Name", "a person's name"), ("last_name", "a person's name"),
    ("patient_name", "a person's name"), ("Prénom", "a person's name"),
    ("DateOfBirth", "a date of birth"), ("date de naissance", "a date of birth"),
    ("DOB", "a date of birth"), ("mother_dob", "a date of birth"),
    ("E-mail", "how to reach a person"), ("NHS_Number", "a number that is a person's alone"),
    ("nombre_completo", "a person's name"), ("Nombre y apellidos", "a person's name"),
])  # fmt: skip
def test_a_column_named_for_a_person_is_found(name: str, kind: str) -> None:
    assert named_for(name) == kind


@pytest.mark.parametrize("name", ["drug_name", "country_name", "report_id", "age_group",
                                  "year_of_birth", "event", "patient_id",
                                  # MedDRA's preferred term, in five real projects.
                                  "pt_name", "llt_name",
                                  # French writes a count under it (round 1 of #937).
                                  "Nombre", "nombres", "nombre_de_cas"])
def test_a_column_named_for_something_else_is_not(name: str) -> None:
    assert named_for(name) is None


def test_a_column_name_is_written_plainly() -> None:
    assert plain("DateOfBirth") == plain("Date of birth") == plain("date-of-birth")


def _table(text: str):
    return identifiers_in(lambda: io.BytesIO(text.encode("utf-8")), ".csv")


def test_a_shared_tables_identifiers_are_said_by_column_and_count_never_by_value() -> None:
    found = _table("id,Name,contact,ip,notes\n1,Jane Doe,jane@hospital.fr,8.8.8.8,seen\n"
                   "2,John Roe,john@clinic.org,1.1.1.1,ok\n")  # fmt: skip
    said = [column.said() for column in found]
    assert said == ["column 'Name': its name says a person's name",
                    "column 'contact': e-mail address, 2 values",
                    "column 'ip': IP address, 2 values"]  # fmt: skip
    assert not any(v in "".join(said) for v in ("Jane", "jane@", "8.8.8.8"))


def test_a_weak_kind_counts_only_where_it_is_most_of_the_column() -> None:
    """One record number in ten passes the NHS number's check by chance: a column of record
    numbers is not a column of NHS numbers."""
    valid = ["9434765919", "4010232137"]
    others = [f"{n:010d}" for n in range(1000000000, 1000000040) if not numbers.nhs(f"{n:010d}")]
    rows = valid + others[: int(len(valid) / WEAK_SHARE) - len(valid) + 1]
    assert _table("record\n" + "\n".join(rows) + "\n") == []
    assert [c.said() for c in _table("record\n" + "\n".join(valid) + "\n")] == [
        "column 'record': NHS number, 2 values"]


def test_a_header_that_is_a_value_is_named_by_its_place() -> None:
    (found,) = _table("jane@hospital.fr,1\njohn@clinic.org,2\n")
    assert found.column == "column 1"


# -- package, deposit and check ------------------------------------------------------------


def _ready(root: Path, **package) -> None:
    (root / "LICENSE").write_text("MIT License\n", encoding="utf-8")
    document = yaml.safe_load((root / "paper.yaml").read_text(encoding="utf-8"))
    document["package"] = {**document.get("package", {}), "licence": "MIT", **package}
    (root / "paper.yaml").write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")


def _custodian(root: Path) -> None:
    authors = yaml.safe_load((root / "authors.yaml").read_text(encoding="utf-8"))
    authors["roles"] = {**authors.get("roles", {}), "data_custodian": "Sample"}
    (root / "authors.yaml").write_text(yaml.safe_dump(authors, allow_unicode=True),
                                       encoding="utf-8")


def _plant(root: Path, relative: str, text: str) -> Path:
    path = root / relative
    path.write_text(path.read_text(encoding="utf-8") + text, encoding="utf-8")
    return path


def test_a_key_in_a_script_stops_the_package_and_check_and_is_never_printed(
    project: Path, capsys
) -> None:
    _ready(project)
    assert main(["package", str(project), "--dry-run"]) == 0, capsys.readouterr().out
    (project / "analysis" / "helpers.py").write_text(f"AUTH = '{GITHUB}'\n", encoding="utf-8")
    assert main(["package", str(project), "--skip-checks"]) == 1
    out = capsys.readouterr().out
    assert "analysis/helpers.py, line 1: a key of the kind betterleaks names github-pat" in out
    assert GITHUB not in out and GITHUB[4:] not in out
    assert not (project / "build" / "package").exists()
    main(["check", str(project), "--json"])
    out = capsys.readouterr().out
    assert "key-in-script" in out and GITHUB[4:] not in out


def test_a_password_named_in_code_passes_and_one_in_an_environment_file_stops(
    project: Path, capsys
) -> None:
    """`password = args.password` in a script is a variable; `PGPASSWORD=...` in an
    environment file is the password (round 1 of #937)."""
    _ready(project)
    (project / "analysis" / "connect.py").write_text(
        "def connect(args):\n    return db.connect(\n        user=args.user,\n"
        "        password=args.password\n    )\n", encoding="utf-8")  # fmt: skip
    assert main(["package", str(project), "--dry-run", "--skip-checks"]) == 0, \
        capsys.readouterr().out  # fmt: skip
    main(["check", str(project), "--json"])
    assert "key-in-script" not in capsys.readouterr().out
    (project / "analysis" / "db.env").write_text("PGPASSWORD=correcthorse\n", encoding="utf-8")
    assert main(["package", str(project), "--dry-run", "--skip-checks"]) == 1
    out = capsys.readouterr().out
    assert "analysis/db.env, line 1: a password written into the file" in out
    assert "correcthorse" not in out


def test_a_home_path_in_a_script_warns_and_stops_nothing(project: Path, capsys) -> None:
    _ready(project)
    (project / "analysis" / "paths.R").write_text(
        'x <- 1\n# raw extract: "C:/Users/jane/Desktop/faers.csv"\n', encoding="utf-8")
    assert main(["package", str(project), "--dry-run", "--skip-checks"]) == 0
    out = capsys.readouterr().out
    assert "a path on the author's own computer" in out and "jane" not in out


def test_a_direct_identifier_in_shared_data_waits_for_the_custodian(
    project: Path, capsys
) -> None:
    """A data file beside the scripts goes in whole; a column of e-mail addresses in it stops
    the package until the data custodian signs it off, and a change to the file asks again."""
    _ready(project)
    _custodian(project)
    contacts = project / "analysis" / "contacts.csv"
    contacts.write_text("id,email\n1,jane@hospital.fr\n2,john@clinic.org\n", encoding="utf-8")
    assert main(["package", str(project), "--skip-checks"]) == 1
    out = capsys.readouterr().out
    assert "column 'email'" in out and "e-mail address, 2 values" in out
    assert "jane@hospital.fr" not in out
    assert main(["sign", str(project), "--as", "Sample", "--finding",
                 "PACKAGE/custodian/identifiers"]) == 0  # fmt: skip
    capsys.readouterr()
    assert main(["package", str(project), "--skip-checks"]) == 0, capsys.readouterr().out
    contacts.write_text(contacts.read_text(encoding="utf-8") + "3,ann@clinic.org\n",
                        encoding="utf-8")  # fmt: skip
    assert main(["package", str(project), "--skip-checks", "--dry-run"]) == 1


def test_a_shared_file_the_tool_cannot_read_is_said(project: Path, capsys) -> None:
    _ready(project)
    (project / "analysis" / "extract.rds").write_bytes(b"X\n\0\0\0")
    assert main(["package", str(project), "--dry-run", "--skip-checks"]) == 0
    assert "nothing looked in it for direct identifiers" in capsys.readouterr().out


def test_a_key_in_the_plan_stops_its_preregistration(project: Path, capsys) -> None:
    from test_deposit import unfrozen

    unfrozen(project)
    _plant(project, "design/plan.md", f"\nThe extract is read with token {REDCAP[:4]}"
           f"\n\nredcap_token: {REDCAP}\n")  # fmt: skip
    assert main(["deposit", str(project), "--target", "zenodo", "--bundle", "preregistration",
                 "--dry-run"]) == 1  # fmt: skip
    out = capsys.readouterr().out
    assert "deposit-key" in out or "design/plan.md, line" in out
    assert REDCAP not in out


def test_nothing_is_sent_to_try_a_key(project: Path, monkeypatch) -> None:
    """A key found is never tried with its provider: no connection is opened."""
    import socket

    def refused(*_args, **_kwargs):
        raise AssertionError("a connection was opened")

    monkeypatch.setattr(socket, "create_connection", refused)
    monkeypatch.setattr(socket.socket, "connect", refused)
    _ready(project)
    (project / "analysis" / "helpers.py").write_text(f"AUTH = '{GITHUB}'\n", encoding="utf-8")
    assert main(["package", str(project), "--dry-run", "--skip-checks"]) == 1

