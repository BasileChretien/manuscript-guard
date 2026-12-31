"""A key, token or password in what `audit` or `compare` says is said as `[key withheld]`, as
`check` says it (`findings.Finding`): in a finding, in a note, in a file's name, and wherever it
is written, the text, `--json` with what each message is made of, the page, the PDF, the drafts.
What the tool prints is kept in CI logs and pasted into issues.

The tokens here are invented, and put together at run time: none is written in the repository."""

from __future__ import annotations

import hashlib
import json
import re
import zipfile
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest
from test_audit_commented import docx

from manuscript_guard import web
from manuscript_guard.audit import Candidate
from manuscript_guard.auditing.report import INPUTS, Item, about, of_number
from manuscript_guard.cli import main
from manuscript_guard.findings import INFO, WARN, Finding, Question
from manuscript_guard.keys import NONE, Keyed, digest, key, statistic
from manuscript_guard.said import Said, say
from manuscript_guard.sent.keys import WITHHELD

#: Two tokens of GitHub's shape, one in the paper's text and one in a file's name.
IN_TEXT = "ghp_" + "a1B2c3D4e5" * 3 + "f6G7h8"
IN_A_NAME = "ghp_" + "Z9y8X7w6V5" * 3 + "u4T3s2"

#: Its number 1.93, in no output, stands beside a token, and so does the interval that does not
#: hold its estimate. What is cut inside a token is in `tests/test_cuts.py`.
PAPER = f"""# Abstract

The odds ratio was 1.87 (95% confidence interval 1.42 to 2.46).

# Results

With {IN_TEXT} the odds ratio was 1.93 (95% confidence interval 2.42 to 2.46).

# References

1. A. B. Title. J. 2020.
"""
OUTPUT = "name,n,p\nall,55,0.123\nsome,61,0.456\n"


def _folded(text: str) -> str:
    """`text` in lower case with no sign or space, as a number's key was made of it."""
    return re.sub(r"[\W_]", "", text.casefold())


#: Every eight letters and digits in a row of either token: what a part of one would hold.
PIECES = {_folded(token)[at : at + 8] for token in (IN_TEXT, IN_A_NAME)
          for at in range(len(_folded(token)) - 7)}  # fmt: skip


def _shown(text: str) -> list[str]:
    """Each line of `text` that holds a part of either token, however it is written."""
    return [line for line in text.splitlines()
            if any(piece in _folded(line) for piece in PIECES)]  # fmt: skip


def _held(text: str) -> None:
    """`text` says a key withheld, and no part of either token."""
    assert WITHHELD in text
    assert not _shown(text)


def _write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


@pytest.fixture
def given(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """`audit` of a folder with the paper in it, named with a token, and a file the audit passes
    over, named so too, against an output beside one it cannot read, named so again."""
    monkeypatch.chdir(tmp_path)
    papers, outputs = tmp_path / "papers", tmp_path / "outputs"
    papers.mkdir()
    outputs.mkdir()
    _write(papers / f"{IN_A_NAME}.md", PAPER)
    (papers / f"old {IN_A_NAME}.doc").write_bytes(b"\xd0\xcf\x11\xe0")
    _write(outputs / "t.csv", OUTPUT)
    _write(outputs / f"{IN_A_NAME}.json", "{ not JSON")
    return ["audit", "papers", "--against", "outputs"]


def _strings(value: object, name: str = "") -> Iterator[tuple[str, str]]:
    """Each text in a JSON value, with the name it stands under."""
    if isinstance(value, str):
        yield name, value
    elif isinstance(value, dict):
        for key_, one in value.items():
            yield from _strings(one, key_)
    elif isinstance(value, list):
        for one in value:
            yield from _strings(one, name)


def _json_held(printed: str) -> None:
    """Nothing `--json` says holds a token, `said` and the keys among it; a finding's `path`
    alone names its file as it is, which a program opens."""
    said = json.loads(printed)
    _held("\n".join(text for name, text in _strings(said)
                    if name not in ("path", "old", "new", "letter", "comments")))  # fmt: skip


# ------------------------------------------------------------------------- what audit writes


@pytest.mark.parametrize("more", [[], ["--details"], ["--editor"], ["--editor", "--details"]],
                         ids=["report", "details", "editor", "editor, details"])  # fmt: skip
def test_no_key_is_printed_in_an_audit_s_report(given: list[str], capsys, more) -> None:
    assert main([*given, *more]) == 0
    printed = capsys.readouterr()
    _held(printed.out)
    assert not _shown(printed.err)


@pytest.mark.parametrize("more", [[], ["--editor"]], ids=["report", "editor"])
def test_no_key_is_printed_in_an_audit_s_json(given: list[str], capsys, more) -> None:
    assert main([*given, *more, "--json"]) == 0
    printed = capsys.readouterr().out
    _json_held(printed)
    found = json.loads(printed)["findings"]
    # The token holds numbers, and is itself a number in no output, by which it is keyed.
    (token,) = [f for f in found if f["code"] == "not-found" and WITHHELD in f["message"]]
    assert token["context"].startswith(f"With {WITHHELD} the odds ratio was 1.93")
    assert token["said"]["message"] == {"pattern": "{number} is in no output given",
                                        "values": {"number": WITHHELD}}
    assert token["key"].startswith(f"audit|not-found|{WITHHELD} ~")
    (passed,) = [f for f in found if f["code"] == "passed-over"]
    assert f"old {WITHHELD}.doc" in passed["message"]
    assert WITHHELD in json.dumps(passed["said"])


@pytest.mark.parametrize("flag", ["--report-draft", "--letter"])
def test_no_key_is_written_in_a_draft(given: list[str], tmp_path: Path, flag: str) -> None:
    assert main([*given, flag, "draft.md"]) == 0
    _held((tmp_path / "draft.md").read_text(encoding="utf-8"))


def test_no_key_is_written_in_a_draft_for_word(given: list[str], tmp_path: Path) -> None:
    from manuscript_guard.text.docx import read_docx

    assert main([*given, "--report-draft", "draft.docx"]) == 0
    _held(read_docx(tmp_path / "draft.docx"))


@pytest.mark.parametrize("details", [False, True])
def test_no_key_is_in_what_the_page_and_the_pdf_draw(given: list[str], details: bool) -> None:
    """Both are drawn from one view of the report (`report.view`)."""
    drawn = web.view([*given, *(["--details"] if details else [])])
    _held(drawn["out"])
    _held("\n".join(text for _name, text in _strings(drawn["view"])))


def test_the_pdf_is_titled_with_no_key(given: list[str], monkeypatch) -> None:
    """The PDF is titled by the paper's file."""
    from manuscript_guard.auditing import report_pdf

    titled = []
    real = report_pdf.written
    monkeypatch.setattr(report_pdf, "written", lambda drawn, title, *args, **kwargs:
                        titled.append((drawn, title)) or real(drawn, title, *args, **kwargs))
    assert main([*given, "--pdf", "report.pdf"]) == 0
    ((drawn, title),) = titled
    _held(title)
    _held("\n".join(text for _name, text in _strings(drawn)))


def test_the_editor_s_pdf_says_no_key(given: list[str], monkeypatch) -> None:
    """It draws each finding's place itself, and is titled by the paper's file too."""
    from manuscript_guard.auditing import editor_pdf

    drawn = []
    for name in ("_cover", "_kind"):
        real = getattr(editor_pdf, name)
        monkeypatch.setattr(editor_pdf, name, lambda pdf, *said, real=real, **more:
                            drawn.append(said) or real(pdf, *said, **more))  # fmt: skip
    assert main([*given, "--editor", "--pdf", "report.pdf"]) == 0
    _held("\n".join(text for _name, text in _strings([list(said) for said in drawn])))


def test_an_audit_that_could_not_run_says_no_key(given: list[str], capsys) -> None:
    """The files it was given are named by why it did not run, on stderr and in `--json`."""
    Path("papers", f"{IN_A_NAME}.md").unlink()
    for more in ([], ["--json"]):
        assert main([*given, *more]) == 2
        printed = capsys.readouterr()
        _held(printed.err)
        if more:
            _json_held(printed.out)


def test_a_comment_beside_a_key_says_none_and_keeps_its_place(tmp_path: Path) -> None:
    """The commented copy is the author's own document, whose text stays as it is; what a
    comment says of it withholds the key, and stands at its words all the same."""
    from manuscript_guard.audit import audit
    from manuscript_guard.auditing.commented import notes_of, write

    line = f"With {IN_TEXT} the odds ratio was 1.93 (95% CI 2.42 to 2.46) in the group."
    paper = docx(tmp_path / "paper.docx",
                 f"<w:p><w:r><w:t>Results</w:t></w:r></w:p><w:p><w:r><w:t>{line}</w:t></w:r></w:p>")
    output = _write(tmp_path / "t.csv", OUTPUT)
    notes = [note for note in notes_of(audit([paper], [output]), paper)
             if IN_TEXT in note.around]  # fmt: skip
    assert notes and not _shown("\n".join(note.comment for note in notes))
    written = write(paper, tmp_path / "copy.docx", notes, date="2026-12-24T00:00:00Z")
    assert (written.placed, written.listed) == (len(notes), ())


def _paragraph(text: str, style: str = "") -> str:
    styled = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
    return f"<w:p>{styled}<w:r><w:t>{text}</w:t></w:r></w:p>"


def test_a_comment_stands_at_the_line_with_the_key_and_not_at_one_like_it(tmp_path: Path) -> None:
    """The paragraph is found by the quote as the paper has it: what is left of it once the
    key is withheld may stand in an earlier one (round 1 of #1248)."""
    from manuscript_guard.audit import audit
    from manuscript_guard.auditing.commented import notes_of, write

    paper = docx(tmp_path / "paper.docx", _paragraph("Results", "Heading1")
                 + _paragraph("The token is: see below.") + _paragraph(f"The token is: {IN_TEXT}"))
    report = audit([paper], [_write(tmp_path / "t.csv", OUTPUT)])
    notes = [note for note in notes_of(report, paper) if IN_TEXT in note.around]
    assert notes
    written = write(paper, tmp_path / "copy.docx", notes, date="2026-12-24T00:00:00Z")
    assert (written.placed, written.listed) == (len(notes), ())
    body = zipfile.ZipFile(tmp_path / "copy.docx").read("word/document.xml").decode("utf-8")
    first = body[: body.index("commentRangeStart")]
    assert "see below" in first


@pytest.mark.parametrize("before", ["Setup with", "What was set up in the ward, and then with"])
def test_a_heading_that_holds_a_key_names_a_place_without_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys, before: str
) -> None:
    """A Word paper's finding is placed by the heading over it: in the report, in `--json`,
    which gives it beside the finding, and in a comment. It is cut at 60 characters, and a
    token cut there is known for one no longer (round 1 of #1248)."""
    monkeypatch.chdir(tmp_path)
    docx(tmp_path / f"{IN_A_NAME}.docx", _paragraph(f"{before} {IN_TEXT}", "Heading1")
         + _paragraph("The odds ratio was 1.93 in the group, and 4.07 in the other."))  # fmt: skip
    _write(tmp_path / "t.csv", OUTPUT)
    audit = ["audit", f"{IN_A_NAME}.docx", "--against", "t.csv"]
    for more in ([], ["--details"], ["--editor"]):
        assert main([*audit, *more]) == 0
        _held(capsys.readouterr().out)
    for more in ([], ["--editor"]):
        assert main([*audit, *more, "--json"]) == 0
        printed = capsys.readouterr().out
        _json_held(printed)
        headings = {text for name, text in _strings(json.loads(printed)) if name == "heading"}
        assert headings == {f"{before} {WITHHELD}"}
    assert main([*audit, "--commented", "copy.docx"]) == 0
    assert not _shown(capsys.readouterr().err)
    comments = zipfile.ZipFile(tmp_path / "copy.docx").read("word/comments.xml").decode("utf-8")
    assert "1.93" in comments and not _shown(comments)


# ----------------------------------------------------------------------- what compare writes


@pytest.fixture
def versions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """`compare` of two versions, the second named with a token and with one in its text."""
    monkeypatch.chdir(tmp_path)
    _write(tmp_path / "v1.md", PAPER.replace(IN_TEXT, "care").replace("1.93", "1.91"))
    _write(tmp_path / f"{IN_A_NAME}.md", PAPER)
    return ["compare", "v1.md", f"{IN_A_NAME}.md"]


def test_no_key_is_written_by_a_comparison(versions: list[str], tmp_path: Path, capsys) -> None:
    assert main([*versions, "--report-draft", "draft.md"]) == 0
    _held(capsys.readouterr().out)
    _held((tmp_path / "draft.md").read_text(encoding="utf-8"))
    assert main([*versions, "--json"]) == 0
    _json_held(capsys.readouterr().out)
    assert main([*versions, "--out", "report.txt"]) == 0
    _held((tmp_path / "report.txt").read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- an item's own


SAID = f"With {IN_TEXT} the ratio was 7"
SHOWN = f"With {WITHHELD} the ratio was 7"


def _item(**given: object) -> Item:
    fields = {"message": "7 is in no output given", "context": SAID, "path": Path("paper.md"),
              "line": 3, **given}  # fmt: skip
    return Item(INPUTS, "audit", "not-found", severity=WARN, counted=False, **fields)


def test_an_item_withholds_a_key_in_all_it_says() -> None:
    item = _item(message=say("{file}: not read", file=SAID), hint=SAID, refereed=SAID,
                 listed={"forms": [{"form": IN_TEXT, "message": say("{it} is new", it=IN_TEXT),
                                    "path": f"{IN_TEXT}.md", "line": 3, "context": SAID,
                                    "key": "G14|c|s|-"}],
                         "passed_over": [IN_TEXT, "RNA"]})  # fmt: skip
    assert (item.context, item.hint, item.refereed) == (SHOWN, SHOWN, SHOWN)
    assert item.message == f"{SHOWN}: not read" and isinstance(item.message, Said)
    assert (item.message.pattern, item.message.values) == ("{file}: not read", {"file": SHOWN})
    (form,) = item.listed["forms"]
    assert (form["form"], form["context"], form["line"]) == (WITHHELD, SHOWN, 3)
    assert form["message"].values == {"it": WITHHELD}
    # Its file and its key stay as they are: a program opens the one and pairs by the other.
    assert (form["path"], form["key"]) == (f"{IN_TEXT}.md", "G14|c|s|-")
    assert item.listed["passed_over"] == [WITHHELD, "RNA"]


def test_an_item_with_no_key_in_it_is_as_it_was_given() -> None:
    listed = {"forms": [{"form": "RNA", "path": None, "line": 3}]}
    context, message = "a quoted line", say("{number} is in no output", number="7")
    item = _item(message=message, context=context, listed=listed)
    assert item.message is message and item.context is context and item.listed is listed
    assert item.keyed_on is None and item.withheld_subject is None


def test_a_key_withheld_moves_no_finding_s_key() -> None:
    """A key from the context, or from the message, is made of what the audit said before the
    withholding, and stays the key it was; so does one copied, marked anew or given a sentence."""
    from manuscript_guard.keys import paths_of

    paths = paths_of(Path("paper.md"))
    for given_ in ({}, {"context": None, "message": f"{IN_TEXT}.csv: not read"}):
        item = _item(**given_)
        was = Keyed("audit", "not-found", None, context=given_.get("context", SAID),
                    message=given_.get("message", ""), paths=paths)  # fmt: skip
        assert IN_TEXT not in f"{item.message}{item.context}"
        assert key(item.keyed()) == key(was)
        assert key(replace(item, severity=INFO).keyed()) == key(was)


def test_a_subject_that_holds_a_key_is_withheld_from_the_item_s_key() -> None:
    """The key of a note about a file is made of the file's name: where that holds a token, the
    key says it withheld and the digest of what it was, so that two files keep two keys, and a
    copy keeps its own, as a finding of `check` does (`keys.SCHEME` 4)."""
    named = [about(_item(), f"{token}.csv", NONE) for token in (IN_TEXT, IN_A_NAME)]
    keys = [key(item.keyed()) for item in named]
    assert len(set(keys)) == 2
    for item, one in zip(named, keys, strict=True):
        assert one.startswith(f"audit|not-found|{WITHHELD}.csv ~") and one.endswith(f"|{NONE}")
        assert key(replace(item, severity=INFO).keyed()) == one
        assert key(about(item, item.subject, NONE).keyed()) == one
    # A number's subject is folded, in lower case and with no sign, and its token with it.
    number = of_number(_item(), Candidate(IN_TEXT, IN_TEXT, Path("paper.md"), 3, SAID))
    assert not _shown(key(number.keyed())) and WITHHELD in number.subject
    # A second reading of what was withheld may find a key where the mark stands: a copy is not
    # read again (round 1 of #948).
    twice = about(_item(), f'password = "&{IN_TEXT}"', NONE)
    assert replace(twice, severity=INFO).subject == twice.subject
    assert "&" in twice.subject


def _keyed_on_a_number(typed: str) -> dict[str, str]:
    """The key of a finding, of a question and of an audit's "not found", each about the number
    `typed`, as G2 and the audit make them."""
    about_it = {"subject": statistic(typed), "sentence": NONE}
    found = of_number(_item(), Candidate(typed, typed, Path("paper.md"), 3, SAID))
    return {"finding": key(Finding("G2", "unclassified-number", "a number", **about_it).keyed()),
            "question": key(Question("G2", "a-question", "a number?", **about_it).keyed()),
            "not found": key(about(found, found.subject, NONE).keyed())}  # fmt: skip


def test_a_token_taken_for_a_number_is_withheld_as_it_was_typed() -> None:
    """It is looked for before the number is folded, in lower case and with no sign, where no
    rule knows it; and the digest after the mark is of what was typed, so that two tokens that
    differ in their letters' case alone keep two keys, spaces aside (`findings.withhold`)."""
    other_case = IN_TEXT[:4] + IN_TEXT[4:].swapcase()
    assert other_case.casefold() == IN_TEXT.casefold() and other_case != IN_TEXT
    typed, other = _keyed_on_a_number(IN_TEXT), _keyed_on_a_number(other_case)
    of_typed = hashlib.sha256(IN_TEXT.encode()).hexdigest()[:12]
    for kind, one in typed.items():
        assert not _shown(one) and not _shown(other[kind]), kind
        assert one.split("|")[2] == f"{WITHHELD} ~{of_typed}", kind
        assert one != other[kind], kind


@pytest.mark.parametrize(
    ("typed", "subject"),
    [("1.93", "1.93"), ("t(29) = 2.05", "t(29)=2.05"), ("P < 0.001", "p<0.001"),
     ("\u22120.5", "-0.5"), ("0\u00b75", "0.5"), ("SK 17", "sk17"), ("5|6", "5/6")],
)  # fmt: skip
def test_a_number_with_no_token_keeps_the_key_it_had(typed: str, subject: str) -> None:
    """Written out, so that the digest or the folding cannot move with the rule."""
    assert _keyed_on_a_number(typed) == {
        "finding": f"G2|unclassified-number|{subject}|{NONE}",
        "question": f"G2|a-question|{subject}|{NONE}",
        "not found": f"audit|not-found|{subject}|{NONE}"}  # fmt: skip


def test_the_editor_reads_a_withheld_number_without_its_digest() -> None:
    """The editor's report says a number not found as its item's subject and the words around
    it; the digest after a subject withheld is its key's, not a reader's."""
    from manuscript_guard.auditing import editor

    quoted = next(kind for kind in editor.KINDS if kind.quoted)
    assert editor._said(about(_item(), IN_TEXT), quoted) == f"{WITHHELD}, in \u201c{SHOWN}\u201d"
    assert editor._said(about(_item(), "7"), quoted) == f"7, in \u201c{SHOWN}\u201d"


def test_a_comparison_keeps_the_key_the_audit_of_its_second_version_gave() -> None:
    """`compare` says a finding of v2's audit after its section's name, in an item of its own."""
    from manuscript_guard.comparing import report as comparing

    said = f"{IN_TEXT}.csv: not read"
    for item in (_item(), _item(context=None, message=said),
                 about(_item(), f'password = "&{IN_TEXT}"', NONE)):  # fmt: skip
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(comparing, "_audit", lambda version, one=item: [one] if version else [])
            ((made, _mark),) = comparing.audited(None, "v2")
        assert IN_TEXT not in f"{made.message}{made.context}{made.subject}"
        was = (made.subject if item.subject else
               "~" + digest(NONE, item.keyed_on if item.context else f"{INPUTS}: {said}"))
        assert made.subject == item.subject
        assert key(made.keyed()).split("|")[2] == was


@pytest.mark.parametrize(("in_v2", "mark"), [(IN_TEXT, "stood in v1"), (IN_A_NAME, "new in v2")])
def test_a_finding_stood_in_the_first_version_only_on_the_same_key(
    tmp_path: Path, capsys, in_v2: str, mark: str
) -> None:
    """Two findings on two tokens read alike once each is withheld, and are two findings
    (round 1 of #1248)."""
    for name, token in (("v1.md", IN_TEXT), ("v2.md", in_v2)):
        _write(tmp_path / name, PAPER.replace("ratio was 1.87", f"ratio with {token} was 1.87")
               .replace(f"With {IN_TEXT} the", "The"))  # fmt: skip
    assert main(["compare", str(tmp_path / "v1.md"), str(tmp_path / "v2.md"), "--json"]) == 0
    marks = {one["mark"] for one in json.loads(capsys.readouterr().out)["findings"]
             if WITHHELD in one["message"] and one["section"] == "v2 audited"}  # fmt: skip
    assert marks == {mark}


# --------------------------------------------------------------- what is left as it is


def test_a_place_a_program_opens_names_its_file_as_it_is(
    given: list[str], versions: list[str], capsys
) -> None:
    """The `path` of a finding is for a program to open (DESIGN.md, Known gaps)."""
    named = f"{IN_A_NAME}.md"
    assert Finding("G2", "a-code", "a message", path=Path(named), line=3).located() == f"{named}:3"
    assert main([*given, "--json"]) == 0
    assert f"papers/{named}" in {one["path"] for one in
                                 json.loads(capsys.readouterr().out)["findings"]}  # fmt: skip
    assert main([*versions, "--json"]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["new"] == named and named in {one["path"] for one in printed["findings"]}


def test_the_table_of_cited_sentences_quotes_them_as_they_are(tmp_path: Path) -> None:
    """The referee judges a cited sentence by its words (DESIGN.md, Known gaps)."""
    paper = _write(tmp_path / "paper.md", PAPER.replace("2.42 to 2.46).", "2.42 to 2.46) [1]."))
    assert main(["audit", str(paper), "--cited", str(tmp_path / "cited.md")]) == 0
    assert IN_TEXT in (tmp_path / "cited.md").read_text(encoding="utf-8")
