"""What `check`, `audit` and `compare` print holds no key, however the key stands in it: cut
short with the text a finding quotes, beside the words a message puts around it, or before a
full stop. A text is cut to a length by `findings.cut` alone, which looks for a key in the text
around the part shown first, and the source is read here for any other way, and for a cut text
made a plain one, which says no more what it was.

The keys are invented, and put together at run time: none is written in the repository."""

from __future__ import annotations

import ast
import json
import random
import string
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path
from types import SimpleNamespace

import pytest

import manuscript_guard
from manuscript_guard.auditing.report import INPUTS, Item, _from_finding
from manuscript_guard.cli import main
from manuscript_guard.comparing.commands import _quoted as quoted_command
from manuscript_guard.contracts import load_project
from manuscript_guard.currency.records import Entry
from manuscript_guard.findings import WARN, Cut, Finding, cut, first_words, on_one_line
from manuscript_guard.gates.methods import _pair_finding
from manuscript_guard.keys import NONE, digest
from manuscript_guard.literature.passages import Passage
from manuscript_guard.said import say
from manuscript_guard.sent import Sent, check_sent
from manuscript_guard.sent.keys import BESIDE, WITHHELD, keys_in_text, withheld


def invented(prefix: str, size: int, end: str = "") -> str:
    """A key of a provider's shape, the same on every run."""
    drawn = random.Random(f"{prefix}{size}")
    return prefix + "".join(drawn.choices(string.ascii_letters + string.digits, k=size)) + end


#: Keys whose rules end them at a quotation mark, a space or a `;`, as betterleaks writes them.
ANTHROPIC = invented("sk-ant-" + "api03-", 93, "AA")
OPENROUTER = "sk-or-" + "v1-" + "".join(random.Random(7).choices("0123456789abcdef", k=64))
KEYS = {"Anthropic": ANTHROPIC, "OpenRouter": OPENROUTER}

#: A paragraph with a key in it, by what kept the key from being known in what is printed: the
#: line cut inside it at 160 characters, our own words around it, the sign after it.
CAUSES = {
    "cut": "word " * 25 + "the rate was 12.7 with {key} in the group.",
    "in our words": "We used {key} for the 412 reports.",
    "before a sign": "We used {key}. The rate was 12.7 ({key}, twice), as [{key}] says: {key}/x.",
}


def _shown(text: str, key: str) -> list[str]:
    """Each line of `text` that holds eight characters in a row of `key`."""
    pieces = {key[at : at + 8].casefold() for at in range(len(key) - 7)}
    return [line for line in text.splitlines()
            if any(piece in line.casefold() for piece in pieces)]  # fmt: skip


def _strings(value: object, name: str = "") -> Iterator[str]:
    """Each text in a JSON value, a finding's `path` apart, which names its file as it is."""
    if isinstance(value, str) and name != "path":
        yield value
    elif isinstance(value, dict):
        for key, one in value.items():
            yield from _strings(one, key)
    elif isinstance(value, list):
        for one in value:
            yield from _strings(one, name)


def _printed(capsys, command: list[str], codes: set[int]) -> dict[str, str]:
    """What a command prints, as text and as `--json`, each text of it on a line of its own."""
    out = {}
    for name, more in (("text", []), ("json", ["--json"])):
        assert main([*command, *more]) in codes
        printed = capsys.readouterr().out
        out[name] = printed if name == "text" else "\n".join(_strings(json.loads(printed)))
    return out


def _held(printed: dict[str, str], key: str) -> None:
    for name, text in printed.items():
        assert WITHHELD in text, name
        assert _shown(text, key) == [], name


@pytest.mark.parametrize("key", KEYS.values(), ids=KEYS)
@pytest.mark.parametrize("cause", CAUSES)
def test_check_prints_no_key(project: Path, capsys, cause: str, key: str) -> None:
    """Beside G2's `unclassified-number`, whose hint is ``terms: [...]`` with the token in it."""
    text = project / "manuscript" / "main.md"
    text.write_text(text.read_text(encoding="utf-8") + f"\n{CAUSES[cause].format(key=key)}\n",
                    encoding="utf-8")  # fmt: skip
    capsys.readouterr()
    _held(_printed(capsys, ["check", str(project)], {1}), key)


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "t.csv").write_text("name,n,p\nall,55,0.123\n", encoding="utf-8")
    return tmp_path


def _paper(path: Path, text: str) -> None:
    path.write_text(f"# Results\n\n{text}\n", encoding="utf-8", newline="\n")


@pytest.mark.parametrize("key", KEYS.values(), ids=KEYS)
@pytest.mark.parametrize("cause", CAUSES)
def test_audit_prints_no_key(folder: Path, capsys, cause: str, key: str) -> None:
    """The folder of outputs is named with the key, `sk-...` before our `/: 1 file(s) in formats
    the audit does not read`."""
    _paper(folder / "paper.md", CAUSES[cause].format(key=key))
    (folder / key).mkdir()
    (folder / key / "old.doc").write_bytes(b"\xd0\xcf\x11\xe0")
    command = ["audit", "paper.md", "--against", "t.csv", key]
    _held(_printed(capsys, command, {0}), key)
    _held(_printed(capsys, [*command, "--editor"], {0}), key)


@pytest.mark.parametrize("key", KEYS.values(), ids=KEYS)
@pytest.mark.parametrize("cause", CAUSES)
def test_compare_prints_no_key(folder: Path, capsys, cause: str, key: str) -> None:
    text = CAUSES[cause].format(key=key)
    _paper(folder / "v1.md", text)
    _paper(folder / "v2.md", text.replace("12.7", "13.9").replace("412", "498"))
    _held(_printed(capsys, ["compare", "v1.md", "v2.md"], {0}), key)


@pytest.mark.parametrize("key", KEYS.values(), ids=KEYS)
@pytest.mark.parametrize("words", [9, 29], ids=["among the versions", "where it changed"])
def test_compare_prints_no_key_of_a_command_it_quotes_short(
        folder: Path, capsys, words: int, key: str) -> None:
    """What an author's own command stands for is quoted to a length, one among the versions and
    another where it changed. A text so cut still knows what it was. The mark of a footnote keeps
    the command from being read as its words, which are then the text's (Known gaps)."""
    stands = "word " * words + key
    for version, one in (("v1", "412"), ("v2", stands)):
        lines = (r"\documentclass{article}", rf"\newcommand{{\total}}{{{one}\footnotemark}}",
                 r"\begin{document}", r"\section{Results}", r"We counted \total{} adults.",
                 r"\end{document}")  # fmt: skip
        (folder / f"{version}.tex").write_text("\n".join(lines), encoding="utf-8")
    _held(_printed(capsys, ["compare", "v1.tex", "v2.tex"], {0}), key)
    length = 5 * words + 15
    assert quoted_command(stands, length).typed == f"'{stands[: length - 3]}...'"


def test_a_token_known_by_its_name_alone_is_named_as_a_number(folder: Path, capsys) -> None:
    """What stays printed: the audit takes the token for a number of the paper, and by itself
    nothing says that it is one. The line it stands on withholds it (Known gaps)."""
    token = "".join(random.Random(5).choices("0123456789ABCDEF", k=32))
    _paper(folder / "paper.md", f'We used REDCAP_TOKEN = "{token}" for the rate.')
    assert main(["audit", "paper.md", "--against", "t.csv", "--json"]) == 0
    printed = capsys.readouterr().out
    assert f"{token} is in no output given" in printed
    assert f'REDCAP_TOKEN = \\"{WITHHELD}\\"' in printed


# --------------------------------------------------------------------------------- the cut


LINE = "The rate was 12.7 with {} in the group."


@pytest.mark.parametrize("end", range(23, 23 + len(ANTHROPIC)))
def test_a_key_the_cut_goes_through_is_withheld_whole(end: int) -> None:
    line = LINE.format(ANTHROPIC)
    assert cut(line, end) == (LINE[:23] + WITHHELD if end > 23 else LINE[:23])
    # And the other end: a window that starts inside it.
    assert cut(line, start=end) == WITHHELD + LINE[25:]
    past = max(0, end + 4 - 23 - len(ANTHROPIC))
    assert cut(line, end + 4, end) == WITHHELD + LINE[25 : 25 + past]


def test_a_text_with_no_key_is_the_slice() -> None:
    line = LINE.format("care")
    for start, end in ((None, 9), (4, 20), (-12, None), (None, -3), (50, 60), (None, 500)):
        shown = cut(line, end, start)
        assert shown == line[start:end] and type(shown) is str


def test_a_key_is_known_by_the_name_before_the_cut_and_the_quote_after_it() -> None:
    """A value given to a key's name is no key by its shape: parted from its name, or from the
    quotation mark that ends it, it would be read as any word."""
    value = invented("", 24, "7a")
    line = f'client_secret = "{value}"  # the ward\'s'
    assert cut(line, 30) == f'client_secret = "{WITHHELD}'
    assert cut(line, start=25) == f'{WITHHELD}"  # the ward\'s'


@pytest.mark.parametrize("size", [300, 3_900, 4_180, 9_000, 40_000])
@pytest.mark.parametrize("at", [130, 5_000])
def test_a_token_known_by_its_name_is_withheld_however_long_its_line(at: int, size: int) -> None:
    """A paragraph of a .docx is one line. One of 4,000 characters or more was not read for a
    token its name alone tells (round 1 of #1258), as a line of a file is not, which is data."""
    token = "".join(random.Random(5).choices("0123456789abcdef", k=32))
    before = ("word " * at)[:at]
    line = f'{before}REDCAP_TOKEN = "{token}" ' + "word " * ((size - at) // 5)
    shown = cut(line, at + 30, at - 130)
    assert shown == f'{line[at - 130 : at + 16]}{WITHHELD}'
    assert token[:8] not in withheld(line)
    assert (keys_in_text(line) == []) is (len(line) >= 4_000)


def test_a_part_of_a_key_over_several_lines_is_printed() -> None:
    """What stays printed: a PEM block is known by its first line and its last (Known gaps)."""
    lines = [invented("", 64) for _ in range(3)]
    kind = "PRIVATE " + "KEY-----"
    block = "\n".join([f"-----BEGIN {kind}", *lines, f"-----END {kind}"])
    assert withheld(block) == cut(block, -9) == cut(block.replace("\n", " "), 100) == WITHHELD
    assert cut(block, 100, 60) == block[60:100]


def test_a_key_is_looked_for_in_the_lines_around_the_part_shown() -> None:
    """Not in the whole text, which may be a supplement of a million characters."""
    before, after = "a word " * BESIDE, " and more" * BESIDE
    text = f"{before}{ANTHROPIC}{after}"
    assert cut(text, len(before) + 9, len(before) - 7) == f"a word {WITHHELD}"
    lines = f"one line\nkey {ANTHROPIC}\nanother"
    assert cut(lines, 20) == f"one line\nkey {WITHHELD}"
    assert cut(lines, start=len(lines) - 10) == f"{WITHHELD}\nanother"


def test_a_cut_text_keeps_what_it_was_through_what_a_gate_does_with_it() -> None:
    line = LINE.format(ANTHROPIC)
    typed = line[:40]
    for shown, was in (
        (cut(line, 40), typed), (cut(line, 40) + "...", typed + "..."),
        ("in f: " + cut(line, 40), "in f: " + typed), (repr(cut(line, 40)), repr(typed)),
        (cut(line, 23).rstrip() + "...", line[:23].rstrip() + "..."),
        (on_one_line(cut(line.replace(" ", "  "), 60)), on_one_line(line.replace(" ", "  ")[:60])),
        (first_words(line, 6), " ".join(line.split()[:6]) + " ..."),
    ):  # fmt: skip
        assert (shown.typed if isinstance(shown, Cut) else shown) == was
        assert _shown(shown, ANTHROPIC) == []


def test_a_finding_that_quotes_a_line_cut_through_a_key_keeps_its_own() -> None:
    """The finding's key is made of what the gate quoted before the key was withheld, cut
    through it or not, and so is that of an audit's item made of the finding."""
    line = LINE.format(ANTHROPIC)
    for typed in (line[:60], line[: 23 + len(ANTHROPIC) + 4]):
        shown = cut(line, len(typed))
        for finding in (
            Finding("G3", "figure-source-text-number", "'7' is drawn", context=shown),
            Finding("G3", "figure-source-text-number", say("drawn: {line}", line=shown)),
        ):  # fmt: skip
            quoted = "" if finding.context else "drawn: "
            assert (finding.context or finding.message) == quoted + withheld(shown)
            assert finding.keyed_on == quoted + typed
            assert finding.key == f"G3|figure-source-text-number|~{digest(NONE, quoted + typed)}|-"
            assert replace(finding, severity=WARN).key == finding.key
            item = _from_finding("Figures", finding)
            assert item.as_dict()["key"] == finding.key
            for one in (finding, item):
                assert ANTHROPIC[:12] not in json.dumps(one.as_dict())


def test_a_gate_that_names_a_cut_text_in_its_own_words_keeps_what_it_was() -> None:
    """Put in an f-string, it is a plain text, `[key withheld]` in it, of which the finding's key
    was made: it moved, and two tokens had one (round 1 of #1258)."""
    for size in (28, 29):
        line = f"We used {invented('sk_' + 'live_', size)} for the whole of the analysis here."
        opening = repr(line[:27] + "...")
        entry = Entry("c1", line, "smith")
        for named, was in (
            (entry.named, f"c1 (@smith, {opening})"),
            (replace(entry, kind="novelty").named, f"c1 (a claim of novelty, {opening})"),
            (Passage(1, line, "smith", "words", "p. 1").named, f"passage 1 (@smith, {opening})"),
        ):
            assert named.typed == was.replace(line[:27], line[:57]) and WITHHELD in named
    changed = SimpleNamespace(standing="claim", step="fit", claim=None, found=None,
                              was="word " * 8 + ANTHROPIC)  # fmt: skip
    finding = _pair_finding(changed, {})
    assert WITHHELD in finding.context and finding.keyed_on.startswith("was: word")
    assert ANTHROPIC[:4] in finding.keyed_on


@pytest.mark.parametrize("line", ["We used {}. See Figure 9.", "We used '{}' (Figure 9)",
                                  "word " * 28 + "and {} in Figure 9"])  # fmt: skip
def test_two_lines_that_differ_in_their_key_alone_keep_two_keys(line: str) -> None:
    """They read alike once each is withheld. A finding keyed by its line, in `check` and as an
    audit's item, tells them apart by the digest, and so does one keyed by its subject."""
    keys, shown = [], []
    for size in (28, 29):
        quoted = cut(line.format(invented("sk_" + "live_", size)), 160)
        for finding in (Finding("G2", "pointer-to-nothing", "no Figure 9", context=quoted),
                        Finding("G2", "unclassified-number", "a number", subject=quoted)):
            for one in (finding, _from_finding("Figures", finding)):
                keys.append(one.as_dict()["key"])
                shown.append(one.context)
    assert len(set(keys)) == 4 and keys[::2] == keys[1::2]
    [alike] = {one for one in shown if one}
    assert WITHHELD in alike


def test_a_subject_cut_through_a_key_says_none() -> None:
    line = LINE.format(ANTHROPIC)
    one, other = (Finding("G14", "c", "a name", subject=cut(line, end)) for end in (40, 41))
    assert one.subject.startswith(LINE[:23] + WITHHELD + " ~")
    assert one.key != other.key and _shown(one.key, ANTHROPIC) == []


def test_two_columns_headed_by_two_tokens_have_two_keys(project: Path) -> None:
    heads = [invented("sk_" + "live_", size) for size in (28, 29)]
    sent = Sent("data.csv", "0" * 64, data=f"{','.join(heads)}\na@b.org,c@d.org\n".encode(),
                shared_data=True)  # fmt: skip
    found, _ = check_sent(load_project(project)[0], [sent], gate="G", prefix="package")
    keys = [one.key for one in found if one.code == "package-identifier"]
    assert len(set(keys)) == 2 and all(f"data.csv column '{WITHHELD}' ~" in key for key in keys)


@pytest.mark.parametrize("pattern", ["{file}: not read", "terms: [{file}]", "\\cite{{{file}}}",
                                     "`{file}`, twice", "see {file}."])  # fmt: skip
@pytest.mark.parametrize("key", KEYS.values(), ids=KEYS)
def test_a_value_is_read_apart_from_our_words_around_it(pattern: str, key: str) -> None:
    said = say(pattern, file=key)
    item = Item(INPUTS, "audit", "audit-note", message=said, severity=WARN, counted=False,
                hint=said)  # fmt: skip
    finding = Finding("audit", "audit-note", said, hint=say("so: {said}; {more}", said=said,
                                                            more=[key, "RNA"]))  # fmt: skip
    for one in (item.message, item.hint, finding.message):
        assert one == say(pattern, file=WITHHELD) and one.pattern == pattern
        assert one.values == {"file": WITHHELD}
    assert finding.hint.values["more"] == [WITHHELD, "RNA"]
    assert finding.hint.values["said"].values == {"file": WITHHELD}


# ----------------------------------------------------------------- no text is cut any other way

SOURCE = Path(manuscript_guard.__file__).parent

#: Parts of the package whose words none of the three commands prints: what they cut is another
#: command's, or a file's.
ELSEWHERE = {
    "adding marks to a page": ("annotate.py",),
    "the co-author's page": ("checking/",),
    "the notes a language server gives": ("guide/",),
    "other commands": (
        "cli.py", "cli_checking.py", "cli_review.py", "cli_setup.py", "ci_report.py", "cards.py",
        "from_word.py", "lookup/", "markedup/", "merge.py", "panel/", "preview.py", "proof/",
        "reporting/", "roundtrip.py", "suggestions.py", "tracked.py", "communicate/adapters/",
        "currency/comments.py", "currency/works.py", "deposit/", "diagnostics/", "doctor/",
        "literature/downloads.py", "literature/fetching.py", "setup/", "vault/", "xlsx.py",
    ),
    "a hook": ("hooks.py", "hooks_base.py", "hooks_patch.py", "hooks_words.py"),
    "an analysis script's own errors": ("emit.py", "datasets.py"),
}  # fmt: skip

#: Lengths that count the entries of a list, not the characters of a text.
ENTRIES = frozenset({
    "ANNOTATIONS", "EXAMPLES", "FIRST_PLACES", "LISTED", "MAX_FOUND", "MAX_SEARCH_WORDS", "NAMED",
    "PAGES", "PLACES", "READ_LISTED", "REACH", "SHINGLE", "TITLE_LINES", "_KINDS_NAMED",
    "_MOST_BREAKS", "_NAMED",
})  # fmt: skip

#: What is cut to be read or kept, and not to be printed: the file, and the slice.
READ = {
    # What stands before a password's name, which says whether a value follows it.
    "agent_tools/passwords.py": ("line[max(0, name.start() - 60):name.start()]",),
    "auditing/by_title.py": ("digest[:24]",),
    # Sums of a draft's lines, so many to each variable of the Word file.
    "auditing/draft_word.py": ("sums[at:at + _SUMS]",),
    # Looked for in the document, where a correction is written beside them.
    "auditing/gates.py": ("text[max(opened, start - _AROUND):start]",
                          "text[end:min(closed, end + _AROUND)]"),
    "auditing/sentences.py": ("read[at:at + 200]",),
    "auditing/unnumbered.py": ("first_word(line)[:SORTED]",),
    # Of what Python says it is about to do, the arguments that are paths.
    "confidential.py": ("args[:_EVENTS[event]]",),
    # What the page names before a box's words, which says what they are about.
    "journal_block_words.py": ("_by_lines(before)[-AROUND:]",),
    "gates/abstracts.py": ("source.text[max(0, line.start() - _BESIDE):line.start()]",
                           "source.text[line.end():line.end() + _BESIDE]"),
    "gates/authors.py": ("families[:most]",),
    "gates/bound_units.py": ("text[-40:]",),
    "gates/datasets.py": ("whole[:16]",),
    "gates/figure_files.py": ("data[16:24]", "data[at + 8:at + 17]"),
    "gates/journal_quotes.py": ("raw[:4096]",),
    "gates/language.py": ("prose[max(0, end - 400):end]",),
    "gates/notation.py": ("text[max(0, start - _BACK):start]",
                          "text[max(0, found.start() - _BACK):found.start()]"),
    "gates/numbers_typed.py": ("text[max(line, match.start() - NAMED_WITHIN):match.start()]",),
    # Words, each key in them withheld first.
    "gates/related_methods.py": ("then_words[parted:parted + SHOWN]",
                                 "words[parted:parted + SHOWN]",
                                 "_text_words(lines_withheld(text))[:SHOWN]",
                                 "a[start:start + SHOWN]", "b[start:start + SHOWN]"),
    "gates/sent_scripts.py": ("data[:8192]",),
    "gates/spelling.py": ("sorted(counts, key=lambda word: -counts[word])[:limit]",),
    "gates/typed_citations.py": ("text[max(0, start - _BACK):start]",),
    # A comment's words as its record keeps them, of which a finding quotes 140 characters.
    "compound_file.py": ("directory[number * _ENTRY:(number + 1) * _ENTRY]",),
    "filed_comments.py": ("anchored[:ANCHOR_KEPT]",),
    "hidden/screen.py": ("data[:MAX_TEXT_BYTES]", "text[:MAX_TEXT_BYTES]",
                         "raw[:SUBJECT_AT_MOST]"),
    # The start of a line, read for what it is; the letters of an id; and whole lines of a
    # screening, of which the first are said.
    "letters/commands.py": ("hidden[:_HIDDEN]",),
    "letters/division.py": ("'-'.join(re.findall('[a-z0-9]+', plain))[:24]",),
    "letters/headings.py": ("line[shut + 1:shut + 60]", "line[:LOOKED_AT]", "text[:40]",
                            "line[found[at].end:][:_BRACKETS]"),
    "letters/labels.py": ("line[:len(line) - len(line.lstrip())][:100]",),
    "letters/numbering.py": ("line[-200:]", "line[-60:]"),
    "literature/title_case.py": ("title[max(0, at - _LOOK_BACK):at]",),
    "pointers.py": ("name[:64]",),
    # A reading's sentence as its record keeps it, of which `_shown` prints 72 characters.
    "quote_places.py": ("normalise(text)[:SENTENCE_CHARS]", "kept[:SENTENCE_CHARS]"),
    "reworded.py": ("text[max(0, at - _WORD):at]", "items[:SHOWN]", "found[:SHOWN]"),
    "safexml.py": ("data[:1024]",),
    "sent/__init__.py": ("head[:8192]",),
    "sent/keys.py": ("data[:8192]",),
    "sent/numbers.py": ("text[:17]",),
    # Whole warnings, of which the first are said to a model.
    "serve/proposals.py": ("warned[:_TOLD]",),
    # The letters and figures of a name, and the names it is compared with.
    "serve/verbatim.py": ("self._runs[at:at + size + 1]", "run[:size]", "seen[:_MANY]"),
    # A file's name, made of the finding's id.
    "sign_offs.py": ("re.sub('[^\\\\w.-]+', '-', finding_id.casefold()).strip('-.')[:_SLUG]",),
    "stats/interval_words.py": ("blank[max(0, at - _BRACKET_REACH):at]",),
    "text/latex/mask.py": ("self.text[at:close if close >= 0 else at + 300]",),
    "text/latex/structure.py": ("text[at:at + 300]",),
    # What stands before the word for a telephone, looked at for a line's start or a mark.
    "text/telephones.py": ("text[max(0, label.start() - 40):label.start()]",),
    "web.py": ("str(xhr.responseText).encode('utf-8')[:MAX_BYTES + 1]",),
}  # fmt: skip


def _is_length(bound: ast.expr | None, named: frozenset[str]) -> bool:
    """Whether a slice's bound says a length: a number of 16 or more, a constant, or an
    argument that is a length (`_lengths`); not the length of a constant, a prefix taken off."""
    if bound is None or isinstance(bound, ast.Call) and ast.unparse(bound.func) not in (
            "max", "min"):  # fmt: skip
        return False
    if isinstance(bound, ast.Constant):
        return type(bound.value) is int and bound.value >= 16
    if isinstance(bound, ast.Name):
        return bound.id in named or len(bound.id) > 2 and bound.id.strip("_").isupper() \
            and bound.id not in ENTRIES  # fmt: skip
    return any(_is_length(one, named) for one in ast.iter_child_nodes(bound)
               if isinstance(one, ast.expr))  # fmt: skip


def _lengths(function: ast.FunctionDef | ast.AsyncFunctionDef) -> frozenset[str]:
    """The arguments of a function that are lengths: by their name, or by their default."""
    given = function.args
    asked = given.posonlyargs + given.args
    defaults = [*zip(asked[len(asked) - len(given.defaults) :], given.defaults, strict=True),
                *zip(given.kwonlyargs, given.kw_defaults, strict=True)]  # fmt: skip
    named = {one.arg for one in asked + given.kwonlyargs
             if one.arg in ("limit", "most", "room", "size", "width")}  # fmt: skip
    return frozenset(named | {one.arg for one, default in defaults
                              if _is_length(default, frozenset())})  # fmt: skip


def cuts_in(source: str) -> list[tuple[int, str]]:
    """Each slice of `source` whose bound is a length: its line, and the slice."""
    found = []

    def read(node: ast.AST, named: frozenset[str]) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            named = named | _lengths(node)
        if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Slice):
            said = ast.unparse(node)
            bounds = node.slice.lower, node.slice.upper
            if ".hexdigest()[" not in said and any(_is_length(one, named) for one in bounds):
                found.append((node.lineno, said))
        for child in ast.iter_child_nodes(node):
            read(child, named)

    read(ast.parse(source), frozenset())
    return found


def test_a_text_is_cut_by_one_way_alone() -> None:
    """A gate that quotes `line[:160]` prints what is left of a key there. `findings.cut(line,
    160)` looks for it in the whole line first; a slice that is read, and printed nowhere, is
    added to `READ` with what it is."""
    apart = tuple(name for names in ELSEWHERE.values() for name in names)
    found, listed = [], set()
    for path in sorted(SOURCE.rglob("*.py")):
        name = path.relative_to(SOURCE).as_posix()
        if name.startswith(apart):
            continue
        for line, said in cuts_in(path.read_text(encoding="utf-8")):
            if said in READ.get(name, ()):
                listed.add((name, said))
            else:
                found.append(f"{name}:{line}: {said}")
    assert found == [], "write each as `findings.cut`, or say in `READ` what it is read for"
    assert {(name, said) for name, slices in READ.items() for said in slices} - listed == set()
    assert [name for name in apart if not (SOURCE / name).exists()] == []


@pytest.mark.parametrize("source", [
    "context = line.strip()[:160]", "shown = text[: SHOWN - 3] + '...'", "tail = said[-400:]",
    "around = text[max(0, at - 40) : at + size + 40]",
    "def short(text, width=60):\n    return text[: width - 3]",
    "def short(text, *, limit):\n    return text[:limit]",
])  # fmt: skip
def test_the_scan_finds_a_cut_written_another_way(source: str) -> None:
    assert len(cuts_in(source)) == 1


def test_the_scan_passes_over_what_is_no_cut() -> None:
    assert cuts_in("a = found[:LISTED]\nb = text[2:]\nc = name[len(PREFIX):]\nd = text[at:end]\n"
                   "e = sha256(data).hexdigest()[:16]\nf = rows[1:12]\n") == []  # fmt: skip


#: What cuts a text (`Cut`), a program's own functions that give one apart.
CUTS = frozenset({"cut", "first_words", "on_one_line"})
#: What makes a plain text of a cut one, as an f-string and a slice do.
LOSING = frozenset({
    "capitalize", "casefold", "format", "join", "lower", "lstrip", "removeprefix",
    "removesuffix", "replace", "split", "strip", "title", "translate", "upper",
})  # fmt: skip

#: A cut text made a plain one where no finding is made of it: the file, and the text.
PRINTED = {
    "auditing/letter.py": ("_quoted(item.context)",),
    "auditing/report.py": ("quoted",),
    "currency/command.py": ("_shown(quote)",),
    # Compared with the words a file does not print.
    "hidden/word.py": ("quoted(spot.said).casefold()",),
    "letters/commands.py": ("cut(first, _SHOWN)",),
    "literature/recording.py": ("held.named",),
    # What a program answers of a page of the tool's own.
    "pdf_program.py": ("failed",),
    "quote_places.py": ("words",),
}


@dataclass(frozen=True)
class _File:
    """One file of the package: its functions, each with the names it reads, and what it
    imports, the file it comes from and the name it has there and here."""

    functions: tuple[tuple[ast.FunctionDef, frozenset[str]], ...]
    imports: tuple[tuple[str, str, str], ...]


def _file(source: str) -> _File:
    functions, imports = [], []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.FunctionDef):
            read = {one.id if isinstance(one, ast.Name) else f".{one.attr}"
                    for one in ast.walk(node) if isinstance(one, (ast.Name, ast.Attribute))}
            functions.append((node, frozenset(read)))
        elif isinstance(node, ast.ImportFrom) and node.module:
            where = node.module.removeprefix("manuscript_guard").lstrip(".").replace(".", "/")
            imports += [(where, one.name, one.asname or one.name) for one in node.names]
    return _File(tuple(functions), tuple(imports))


def _is_cut(node: ast.AST, held: set[str], makers: set[str]) -> bool:
    """Whether an expression gives a cut text: a name that holds one, a call of a function or a
    property that gives one (`makers`, a property's name after a `.`), or a text put before or
    after one with `+`."""
    if isinstance(node, ast.Name):
        return node.id in held
    if isinstance(node, ast.Attribute):
        return f".{node.attr}" in makers
    if isinstance(node, ast.Call):
        if isinstance(node.func, ast.Attribute):
            return node.func.attr == "rstrip" and _is_cut(node.func.value, held, makers)
        named = node.func.id if isinstance(node.func, ast.Name) else ""
        return named in makers or named == "repr" and _is_cut(node.args[0], held, makers)
    parts = {ast.IfExp: ("body", "orelse"), ast.BinOp: ("left", "right"), ast.NamedExpr: ("value",)}
    return any(_is_cut(getattr(node, name), held, makers) for name in parts.get(type(node), ()))


def _names_cut(function: ast.FunctionDef, makers: set[str]) -> set[str]:
    """The names a function gives a cut text to."""
    given = [(target, node.value) for node in ast.walk(function) if isinstance(node, ast.Assign)
             for target in node.targets if isinstance(target, ast.Name)]  # fmt: skip
    held: set[str] = set()
    while new := {name.id for name, value in given if _is_cut(value, held, makers)} - held:
        held |= new
    return held


def _known(name: str, file: _File, makers: set[tuple[str, str]]) -> set[str]:
    """What gives a cut text in one file: its own functions and properties, the functions it
    imports, and the properties of a file it imports from."""
    known = {what for where, what in makers if where == name}
    for where, there, here in file.imports:
        known |= {here} if (f"{where}.py", there) in makers else set()
        known |= {what for at, what in makers
                  if what.startswith(".") and at in (f"{where}.py", f"{where}/{there}.py")}
    return known


def _all_makers(files: dict[str, _File]) -> dict[str, set[str]]:
    """What gives a cut text in each file (`_known`)."""
    makers = {("findings.py", one) for one in CUTS}
    while True:
        known = {name: _known(name, file, makers) for name, file in files.items()}
        new = set()
        for name, file in files.items():
            for one, read in file.functions:
                if read.isdisjoint(known[name]):
                    continue
                held = _names_cut(one, known[name])
                if any(isinstance(node, ast.Return) and node.value is not None
                       and _is_cut(node.value, held, known[name]) for node in ast.walk(one)):
                    is_property = any(ast.unparse(d) == "property" for d in one.decorator_list)
                    new.add((name, f".{one.name}" if is_property else one.name))
        if new <= makers:
            return known
        makers |= new


def lost_in(files: dict[str, _File]) -> set[tuple[str, int, str]]:
    """Each cut text made a plain one: its file and line, and the text."""
    lost = set()
    for name, makers in _all_makers(files).items():
        for one, read in files[name].functions:
            if read.isdisjoint(makers):
                continue
            held = _names_cut(one, makers)
            for node in ast.walk(one):
                texts: list[ast.AST] = []
                if isinstance(node, ast.FormattedValue) or \
                        isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Slice):
                    texts = [node.value]
                elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                        and node.func.attr in LOSING:  # fmt: skip
                    texts = [node.func.value, *(part for given in node.args
                                                for part in ast.walk(given))]  # fmt: skip
                if any(_is_cut(text, held, makers) for text in texts):
                    said = node.value if isinstance(node, ast.FormattedValue) else node
                    lost.add((name, node.lineno, ast.unparse(said)))
    return lost


def test_no_cut_text_the_scan_follows_is_made_plain() -> None:
    """`f"was: {cut(line, 160)}"` says no more what the cut text was, and the finding's key is
    made of `[key withheld]`; `"was: " + cut(line, 160)` does. A text that is printed, or
    compared, is added to `PRINTED`. One is followed through names, functions and properties,
    and not in a value of `say`, an object's field, a method or an exception."""
    apart = tuple(name for names in ELSEWHERE.values() for name in names)
    files = {path.relative_to(SOURCE).as_posix(): _file(path.read_text(encoding="utf-8"))
             for path in SOURCE.rglob("*.py")}  # fmt: skip
    lost = {one for one in lost_in(files) if not one[0].startswith(apart)}
    listed = {(name, said) for name, texts in PRINTED.items() for said in texts}
    assert sorted(one for one in lost if (one[0], one[2]) not in listed) == []
    assert listed - {(name, said) for name, _line, said in lost} == set()


@pytest.mark.parametrize("body", [
    "return f'was: {cut(text, 9)}'", "return f'{_short(text)!r}'",
    "shown = text if small else cut(text, 9) + '...'\n    return f'{shown}'",
    "return ' '.join([cut(text, 9), 'more'])", "return '{}'.format(cut(text, 9))",
    "return cut(text, 9).strip()", "return cut(text, 9)[:4]", "return f'{one.named}'",
])  # fmt: skip
def test_the_scan_finds_a_cut_text_made_plain(body: str) -> None:
    other = ("from manuscript_guard.findings import cut\ndef one_line(text):\n"
             "    return cut(text, 9)\nclass One:\n    @property\n    def named(self):\n"
             "        return 'the ' + cut(self.text, 9)\n")  # fmt: skip
    files = {"text/shown.py": _file(other), "gates/one.py": _file(
        "from manuscript_guard.findings import cut\n"
        "from manuscript_guard.text.shown import one_line as _short\n"
        f"def gate(text, small, one):\n    {body}\n")}  # fmt: skip
    assert {name for name, _line, _said in lost_in(files)} == {"gates/one.py"}


def test_the_scan_passes_over_a_cut_text_kept_as_it_is() -> None:
    kept = ("from manuscript_guard.findings import cut\ndef gate(text):\n"
            "    shown = 'was: ' + cut(text, 9).rstrip() + '...'\n"
            "    return say('{it}: {n}', it=repr(shown), n=f'{len(text)}')\n")  # fmt: skip
    assert lost_in({"gates/one.py": _file(kept)}) == set()
