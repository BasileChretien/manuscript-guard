"""The audit's notes on what it read (`keys.Notice`) keep the pattern and the values of what they
say, as a finding does: `--json` gives them, each note's key and its text stay what they were, a
key in one is withheld from its values too, and one written with no pattern is counted."""

from __future__ import annotations

import copy
import json
import pickle
from pathlib import Path
from types import SimpleNamespace

import pytest
from said_again import leaves, sentence, told
from test_audit import make_docx, para
from test_finding_patterns import _tool

from manuscript_guard import audit, compound_file, safexml
from manuscript_guard.auditing import gates, latex, pdf, pdf_layout
from manuscript_guard.cli import main
from manuscript_guard.findings import Finding
from manuscript_guard.keys import Notice
from manuscript_guard.lookup import http
from manuscript_guard.said import Said, say

#: The codes a note on what was read is given in the audit's report.
KINDS = ("headings-read", "passed-over", "not-audited")
#: A token no provider gave, put together here so that this file holds none.
TOKEN = "ghp_" + "A1b2C3d4E5f6G7h8I9" + "j0K1l2M3n4O5p6Q7r8"
STOP = "\\catcode`\\@=11\n"
LATEX = "\\documentclass{article}\n\\begin{document}\nOf 4100 reports.\n"


# --- what a note keeps


def test_a_note_keeps_its_pattern_its_values_and_its_subject_copied_or_not() -> None:
    note = Notice(say("{file}: {count} lines", file="a.md", count=3), "a.md")
    for one in (note, copy.copy(note), copy.deepcopy(note), pickle.loads(pickle.dumps(note)),
                Notice(note, note.subject)):  # fmt: skip
        assert isinstance(one, Notice) and one == "a.md: 3 lines" and one.subject == "a.md"
        assert (one.pattern, one.values) == ("{file}: {count} lines", {"file": "a.md", "count": 3})
    again = note.again("in other words")
    assert (type(again), again, again.subject) == (Notice, "in other words", "a.md")


def test_a_note_given_as_a_text_is_its_own_pattern_with_no_values() -> None:
    note = Notice("a {brace} stands", "a.md")
    assert (note, note.pattern, note.values) == ("a {brace} stands", "a {{brace}} stands", {})
    assert "said" not in Finding("audit", "not-audited", note).as_dict()


# --- its key, and what `--json` gives


def _lines(*texts: str, **more) -> pdf.PdfText:
    """A PDF's text as it is read, made here, so that no pdftotext is needed."""
    headings = tuple((at, text) for at, text in enumerate(texts, 1)
                     if text in ("Abstract", "Methods", "Results", "References"))
    return pdf.PdfText(Path("paper.pdf"), "pdftotext version 24.02.0 (poppler)", 2,
                       "\n".join(texts), tuple(pdf.Place(1 + at // 6, 1 + at % 6)
                                               for at in range(len(texts))),
                       headings, **more)  # fmt: skip


def _papers(root: Path) -> list[list[str]]:
    """The arguments of each audit whose notes are read: a LaTeX paper's folder with a file of
    each kind passed over; one that stopped before an input; a Markdown paper with no heading;
    a Word paper with none and a list; and a PDF."""
    bundle, stopped = root / "bundle", root / "stopped"
    for folder in (bundle / "anc", stopped):
        folder.mkdir(parents=True)
    written = {
        bundle / "paper.tex": LATEX.replace("\\begin{document}", "\\usepackage{my}\n"
                                            "\\begin{document}")
        + "\\if0\\blind\n\\input{names}\n\\fi\n\\begin{thebibliography}{9}\n"
          "\\bibitem{a} Roe A. T. J 2001;1:2-3.\n\\end{thebibliography}\n\\end{document}\n",
        bundle / "my.sty": "\\input{inner}\n", bundle / "inner.tex": "x\n",
        bundle / "names.tex": "Ada Example.\n", bundle / "loose.tex": "x\n",
        bundle / "README.md": "Run 7 of 9.\n", bundle / "anc" / "data.txt": "7 9\n",
        bundle / "figure.pdf": "%PDF-1.4\n", bundle / "old.doc": "{\\rtf1 x}",
        stopped / "paper.tex": LATEX + STOP + "\\input{late}\n\\end{document}\n",
        stopped / "late.tex": "x\n",
        root / "paper.md": "Of 412 patients, 77 fell.\n",
        root / "paper.pdf": "%PDF-1.4\n",
    }  # fmt: skip
    for path, text in written.items():
        path.write_text(text, encoding="utf-8")
    make_docx(root / "paper.docx", para("Of 412 patients, 77 fell.") + para("References")
              + para("1. Roe A. A title of it. T J. 2001;1:2-3."))  # fmt: skip
    return [["bundle"], ["stopped"], ["paper.md"], ["paper.docx"], ["paper.pdf"]]


@pytest.fixture
def notes(tmp_path: Path, monkeypatch, capsys) -> list[dict]:
    return _notes(tmp_path, monkeypatch, capsys)


def _notes(tmp_path: Path, monkeypatch, capsys) -> list[dict]:
    """Each note `audit --json` gives of `_papers`, as the report's finding."""
    given = _papers(tmp_path)
    monkeypatch.chdir(tmp_path)
    read = _lines(
        "Abstract", "Of 412, 77 fell.", "Results", "Of 412, 77 fell.", "Results", "It was so.",
        "References", "1. Roe A. A title of it. T J. 2001;1:2-3.")  # fmt: skip
    monkeypatch.setattr(pdf, "read_pdf", lambda path: read)

    def rebuilt(path: Path):
        raise pdf_layout.NotRebuilt("no word's place is given")

    monkeypatch.setattr(pdf, "read_paragraphs", rebuilt)
    monkeypatch.setattr(pdf, "can_read", lambda: True)
    found = []
    for args in given:
        assert main(["audit", *args, "--json"]) == 0
        found += [one for one in json.loads(capsys.readouterr().out)["findings"]
                  if one["code"] in KINDS]  # fmt: skip
    return found


#: What the key of each note of `notes` names, by its code, as `main` made them before a note
#: kept its pattern (873bb2474): its file or its part, and not a word of what it says.
SUBJECTS = {
    "headings-read": ["paper.docx", "paper.md"],
    "passed-over": ["README.md", "anc/data.txt", "inner.tex", "late.tex", "loose.tex",
                    "names.tex", "old.doc", "pdfs in the folder given"],
    "not-audited": ["paper.docx reference list 1", "paper.pdf", "paper.pdf paragraphs",
                    "paper.pdf pdf 1", "paper.pdf pdf 2", "paper.pdf pdf 3",
                    "paper.pdf reference list 1", "paper.tex reference list 1"],
}  # fmt: skip


def test_a_note_s_key_is_what_it_was_before_it_kept_its_pattern(notes) -> None:
    assert sorted(one["key"] for one in notes) == sorted(
        f"audit|{code}|{subject}|-" for code, about in SUBJECTS.items() for subject in about)


def test_the_key_of_a_note_whose_token_is_withheld_is_what_it_was() -> None:
    """Made on `main` (873bb2474) of the same words with no pattern, by its context and by a
    subject the token is in."""
    note = Notice(say("{file}: lines {first}-{last}, read as the reference list",
                      file=f"{TOKEN}.md", first=1, last=9), f"{TOKEN}.md reference list 1")
    assert Finding("audit", "not-audited", note).key == "audit|not-audited|~95041878a162|-"
    assert Finding("audit", "not-audited", note, subject=note.subject).key == (
        "audit|not-audited|[key withheld].md reference list 1 ~f4ce665348ef|-")


def test_every_note_of_the_report_gives_its_pattern_and_its_values(notes) -> None:
    for one in notes:
        made = told_of(one)
        assert "{file}" in made["pattern"] or "{count} PDF file" in made["pattern"], one
        # No value holds a sentence of its own put together before `say` had it.
        assert not [text for text in leaves(made) if ", so " in text or "; " in text], one


def told_of(note: dict) -> dict:
    """What `--json` gives of a note's sentence, which says the whole of it."""
    from said_again import again

    made = note["said"]["message"]
    assert again(made) == note["message"]
    return made


# --- a key in one


@pytest.mark.parametrize(("note", "said"), [
    (say("{file}: lines {first}-{last}, read as the reference list", file=f"{TOKEN}.md", first=1,
         last=9), {"file": "[key withheld].md", "first": 1, "last": 9}),
    (say("{file}: {none}", file="a.md", none=say("no {what}", what=["b", TOKEN])),
     {"file": "a.md", "none": {"pattern": "no {what}", "values": {
         "what": ["b", "[key withheld]"]}}}),
    # One that shows only in the whole sentence takes the pattern and the values with it.
    (say("password = {what} in {file}", what='"hunter22' + 'xyz9"', file="a.md"), None),
    (f"{TOKEN}.md: it has no heading", None),
], ids=["a value", "a value within one", "the whole sentence", "a text"])  # fmt: skip
def test_a_key_in_a_note_is_in_none_of_what_json_gives_of_it(note, said) -> None:
    found = Finding("audit", "not-audited", Notice(note, "the part"), subject="the part")
    assert isinstance(found.message, Notice) and found.message.subject == "the part"
    assert "[key withheld]" in found.message
    given = found.as_dict()
    assert given["key"] == "audit|not-audited|the part|-"
    assert given.get("said", {}).get("message", {}).get("values") == said
    for shown in (json.dumps(given), found.message.pattern, repr(found.message.values)):
        assert TOKEN not in shown and "hunter22" not in shown, shown


def test_a_note_with_no_key_in_it_is_the_one_it_was() -> None:
    note = Notice(say("{file}: read", file="a.md"), "a.md")
    assert Finding("audit", "not-audited", note).message is note


# --- the count


NOTED = """
from manuscript_guard.keys import Notice
from manuscript_guard.said import say


def _read(name):
    return say("{file} was read", file=name)


def _torn(name):
    return f"{name} is torn"


def notes(name, page):
    said = say("{file} is whole", file=name)
    return [Notice(said, name), Notice(_read(name), name), Notice("no list", name),
            CALL]
"""


@pytest.mark.parametrize("call", ['Notice(f"{name} is lost", name)', "Notice(_torn(name), name)",
                                  "Notice(page.said, name)", 'Notice(said=name + " is lost")',
                                  "Notice(said=name, subject=name)"])  # fmt: skip
def test_a_note_with_no_pattern_is_counted(tmp_path: Path, call: str) -> None:
    home = tmp_path / "manuscript_guard"
    home.mkdir()
    (home / "keys.py").write_text("class Notice(str):\n    subject: str\n", encoding="utf-8")
    left = {}
    for name in ("Notice(said, name)", call):
        (home / "one.py").write_text(NOTED.replace("CALL", name), encoding="utf-8")
        read = _tool().Reader(home).all()
        left[name] = _tool().counted(read)
        assert "no list" in read.patterns
    assert left == {"Notice(said, name)": {}, call: {"one.py": 1}}


# --- the sentences, by each way of saying one


@pytest.mark.parametrize(("span", "text", "by"), [
    ((1, 4), "", None),
    (audit.Listed(1, 4, "a field", False), " a field marks", "a field"),
    (audit.Listed(1, 4, "a field", True), ", on to where a field ends it", "a field"),
])  # fmt: skip
def test_the_note_on_a_reference_list_says_what_marks_it(span, text: str, by) -> None:
    lines = say("lines {first}-{last}", first=2, last=4)
    said = audit._list_said("a.docx", lines, span)
    assert said == f"a.docx: lines 2-4, read as the reference list{text}"
    made = told(said)
    assert made["values"].get("by") == by
    assert made["values"]["lines"] == {"pattern": "lines {first}-{last}",
                                       "values": {"first": 2, "last": 4}}  # fmt: skip


@pytest.mark.parametrize(("end", "text"), [
    (None, "lines 1-2"), (pdf.Place(3, 5), "page 3, line 5"),
    (pdf.Place(3, 9), "page 3, lines 5-9"), (pdf.Place(4, 1), "page 3, line 5 to page 4, line 1"),
])  # fmt: skip
def test_where_a_pdf_s_lines_stand_is_a_sentence_of_its_own(end, text: str) -> None:
    places = {1: pdf.Place(3, 5), 2: end}
    said = pdf.PdfText.stretch(SimpleNamespace(place=places.get), 1, 2)
    assert said == text and set(told(said)["values"].values()) <= {1, 2, 3, 4, 5, 9}


def _word(headings: tuple[int, ...], cells: tuple[int, ...] = ()) -> SimpleNamespace:
    return SimpleNamespace(heading_levels=None, headings=frozenset(headings),
                           cells=frozenset(cells))  # fmt: skip


@pytest.mark.parametrize(("document", "none"), [
    (_word(()), sentence("no paragraph is in a heading style")),
    (_word((3,), (3,)), sentence("no paragraph outside a table is in a heading style")),
    (_word((3,)), sentence("its one paragraph in a heading style names no section alone, and its "
                           "typed titles name an Abstract and a Results")),
    (_word((3, 5)), {"pattern": "none of its {count} paragraphs in a heading style names a section "
                                "alone, and its typed titles name an Abstract and a Results",
                     "values": {"count": 2}}),
])  # fmt: skip
@pytest.mark.parametrize(("titles", "placed", "end"), [
    ([], None, ("and none on a line of its own names a section", None)),
    ([(0, "Methods")], [(0, 1)], ("was read as a heading", {
        "pattern": "the paragraph that names a section alone ({titles})",
        "values": {"titles": ["Methods"]}})),
    ([(0, "Methods"), (4, "Results")], [(0, 1), (4, 1)], ("were read as its headings", {
        "pattern": "the {count} paragraphs that name a section alone ({titles})",
        "values": {"count": 2, "titles": ["Methods", "Results"]}})),
    ([(0, "Methods"), (4, "Results")], None, ("could not be placed: {why}", {
        "pattern": "the {count} paragraphs that name a section alone ({titles})",
        "values": {"count": 2, "titles": ["Methods", "Results"]}})),
])  # fmt: skip
def test_a_word_paper_with_no_heading_style_says_how_it_was_read(
    monkeypatch, document, none, titles, placed, end
) -> None:
    from manuscript_guard.text import docx

    monkeypatch.setattr(docx, "typed_titles", lambda _document: titles)
    monkeypatch.setattr(audit, "typed_heading_levels", lambda _document: placed)
    made = told(audit._headings_said(Path("a/paper.docx"), document, False))
    assert end[0] in made["pattern"] and made["values"]["none"] == none
    assert made["values"].get("named") == end[1]
    assert made["values"]["styles"] == sentence("give its section titles Word's heading styles")


def _taken(count: int, labelled: int) -> SimpleNamespace:
    return SimpleNamespace(taken=tuple(range(count)), labelled=labelled,
                           reader="pdftotext version 24.02.0 (poppler), each word")  # fmt: skip


def test_what_g6_and_g14_read_of_a_pdf_names_the_publisher_s_matter_left_out() -> None:
    whole = told(gates._rebuilt_said("a.pdf", _taken(0, 0)))
    assert whole["values"] == {"file": "a.pdf", "reader": "pdftotext version 24.02.0 (poppler)"}
    beside = told(gates._rebuilt_said("a.pdf", _taken(1, 0)))["values"]["taken"]
    assert beside["pattern"].startswith("the sidebar beside the first page's text, {blocks}")
    assert beside["values"] == {"blocks": {"pattern": "{count} block", "values": {"count": 1}}}
    labelled = told(gates._rebuilt_said("a.pdf", _taken(2, 2)))["values"]["taken"]
    assert labelled["pattern"].startswith("{blocks} that a publisher's label opens")
    assert labelled["values"] == {"blocks": {"pattern": "{count} blocks", "values": {"count": 2}}}
    both = told(gates._rebuilt_said("a.pdf", _taken(3, 2)))["values"]["taken"]
    assert both == {"pattern": "{first}, and {rest}",
                    "values": {"first": beside, "rest": labelled}}  # fmt: skip


@pytest.mark.parametrize(("streams", "values"), [
    (None, {}), (frozenset({compound_file.ENCRYPTED}), {}),
    *((frozenset({stream}), {"called": sentence(str(called)), "program": program,
                             "current": sentence(str(current))})
      for stream, called, program, current in compound_file.KINDS),
])  # fmt: skip
def test_a_file_of_the_old_office_format_is_named_in_a_sentence(monkeypatch, streams,
                                                               values) -> None:  # fmt: skip
    monkeypatch.setattr(safexml, "root_streams", lambda _source: streams)
    made = told(safexml.compound_file_said("a/b.doc", Path("a/b.doc")))
    assert made["values"] == {"file": "a/b.doc", **values}


def test_a_doc_that_is_none_or_cannot_be_read_says_so(tmp_path: Path) -> None:
    (tmp_path / "old.doc").write_bytes(b"{\\rtf1 x}")
    shown = (tmp_path / "old.doc").as_posix()
    assert told(audit.doc_passed_over(tmp_path / "old.doc"))["values"] == {"file": shown}
    gone = told(audit.doc_passed_over(tmp_path / "gone.doc"))
    assert gone["pattern"] == "{file} could not be read ({why}), and was not audited"


def test_a_tex_file_that_cannot_be_read_gives_the_error_apart(tmp_path: Path) -> None:
    made = told(latex.unreadable_said(tmp_path / "gone.tex"))
    assert made["pattern"] == "{file} could not be read, so it was not audited: {why}"
    assert made["values"]["file"] == (tmp_path / "gone.tex").as_posix()


@pytest.mark.parametrize("off", [False, True])
@pytest.mark.parametrize(("hosts", "named"), [
    (["a.org", "a.org"], "a.org"),
    (["a.org", "b.org", "c.org"], {"pattern": "{some} or {last}",
                                   "values": {"some": ["a.org", "b.org"], "last": "c.org"}}),
])  # fmt: skip
def test_why_no_registry_was_reached_is_a_sentence_in_the_note(monkeypatch, capsys, off: bool,
                                                              hosts, named) -> None:  # fmt: skip
    from manuscript_guard import cli_checking

    monkeypatch.setenv(http.NETWORK_OFF, "1" if off else "")
    why = http.offline_said(hosts)
    assert isinstance(why, Said) and ("Codex" in why.pattern) is off
    for call, opens in ((cli_checking._unreached, "The registries: nothing was looked up"),
                        (cli_checking._kept_only, "The registries: only what the lookup")):
        report = SimpleNamespace(not_audited=[])
        call(report, why)
        (note,) = report.not_audited
        assert isinstance(note, Notice) and note.subject == "registries"
        made = told(note)
        assert made["pattern"].startswith(opens) and made["pattern"].endswith(": {why}.")
        assert made["values"]["why"]["values"]["hosts"] == named
    capsys.readouterr()
