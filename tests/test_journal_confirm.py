"""A person's word on a rule of the journal's: `journal --confirm`, `--no-rule` and `--take-out`,
and G4's note of the rules nobody has confirmed (R11's second part).

A rule's words can be on the journal's page and be those of another type of article, which no check
can see. So a person reads the sentence where it stands and says that it is this paper's rule, and
the profile keeps who said so.
"""

from __future__ import annotations

import json
import shutil
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from manuscript_guard import journal_confirm, journal_rules, journal_write, paper_edit
from manuscript_guard.cli import main
from manuscript_guard.contracts import load_project
from manuscript_guard.contracts._schema import read_structured, validate
from manuscript_guard.findings import FAIL
from manuscript_guard.gates import check_journal
from manuscript_guard.gates.journal_confirmed import CODE, check_rules_confirmed
from manuscript_guard.gates.journal_quotes import pages_of
from manuscript_guard.policy import STAGES, apply_stage

EXAMPLE = Path(__file__).resolve().parent.parent / "example"
PROFILES = Path("profiles") / "journals"
PROFILE = PROFILES / "demo-journal.yaml"
PAGE = PROFILES / "sources" / "demo-journal.txt"
TODAY = "2027-01-09"
WHO = "Ada Example"
#: A page that says one thing of every rule a person is asked about.
SAYS = """Brief report

A brief report has at most 150 words in its abstract and 1,500 words in the main text.
It is no longer than 2,500 words in all, and cites up to 15 references.
Its title is at most 120 characters long. It has two figures and one table, three in all.
Give four to six keywords. A paper has at most eight authors.
Use the headings Aim, Methods and Findings, and give the abstract under Purpose and Outcome.
The abstract is structured, and is headed Summary.
State the approval of an ethics committee, and the consent of the persons taking part.
Say who did what under Contributors. Give the registration number of a trial.
Say how tools of artificial intelligence were used, under Use of AI or Declaration of AI.
Send the main document as a Word file or in PDF.
Cite in the Harvard style, by author and year. Write in American English.
Follow the STROBE checklist. Review is double-blind.
Say who paid for the work. Say what interests each author has. Say where the data are.

Beside the abstract
Every paper has three to five highlights, each of at most 85 characters with the spaces.
The key points, under Question and Answer, are no longer than 90 words.
Research in context takes up to 250 words. A plain language summary is welcome.

The graphical abstract
The graphical abstract must be sent. Draw it 1,200 pixels wide and 675 pixels high.
It is never smaller than 800 by 450 pixels, its sides are as 16:9, and it has 300 dpi or more.
Save it in PNG or TIFF, in 2.5 MB at most, with no more than 40 words and six labels.
Describe it in 250 characters or fewer. Its letters are of 8 points at least.

The files of the figures
Send each figure in EPS or TIFF. Photographs need 300 dpi, mixed art 600 and line art 1,200.
Nothing goes over 2,400 dpi. A figure is 8.5 cm or 17.5 cm wide, and 230 mm high at most.
A file has at most 20 MB. Letters are of 7 points or more, and lines of half a point, 0.5 pt.
A legend has up to 300 words. Alternative text is asked for, in 150 characters.
Figures are printed in grey. All of this applies once a paper is accepted.
"""


@pytest.fixture(autouse=True)
def _one_day(monkeypatch: pytest.MonkeyPatch) -> None:
    class Day(date):
        @classmethod
        def today(cls) -> date:
            return date.fromisoformat(TODAY)

    for module in ("journal_confirm", "journal_pages"):
        monkeypatch.setattr(f"manuscript_guard.{module}.date", Day)


@pytest.fixture
def paper(tmp_path: Path) -> Path:
    """The example's settings and its journal profile, and nothing else."""
    root = tmp_path / "paper"
    root.mkdir()
    for name in ("paper.yaml", "authors.yaml"):
        shutil.copy2(EXAMPLE / name, root / name)
    shutil.copytree(EXAMPLE / "profiles" / "journals", root / PROFILES)
    return root


@pytest.fixture
def begun(paper: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """A paper whose journal has a page and a profile with no rule in it."""
    saved = tmp_path / "says.txt"
    saved.write_text(SAYS, encoding="utf-8")
    (paper / PROFILE).unlink()
    (paper / PAGE).unlink()
    assert main(["journal", str(paper), "--begin", "demo-journal", "--name", "A journal", "--url",
                 "https://example.invalid/brief", "--store", str(saved)]) == 0  # fmt: skip
    capsys.readouterr()
    return paper


def _run(root: Path, capsys: pytest.CaptureFixture[str], *words: str, ends: int = 0) -> dict:
    capsys.readouterr()
    assert main(["journal", str(root), *words, "--json"]) == ends, capsys.readouterr()
    said = json.loads(capsys.readouterr().out)
    assert said["ok"] is (ends == 0) and (said["error"] is None) is (ends == 0)
    assert bool(said["wrote"]) is (said["wrote"] != []) and (ends == 0 or not said["wrote"])
    return said


def _rule(said: dict, key: str) -> dict:
    (found,) = [one for one in said["rules"] if one["rule"] == key]
    return found


def _text(root: Path) -> str:
    return (root / PROFILE).read_bytes().decode("utf-8")


def _change(root: Path, *edits: tuple[str, str]) -> None:
    text = _text(root)
    for old, new in edits:
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    (root / PROFILE).write_bytes(text.encode("utf-8"))


def _held(root: Path) -> dict[str, Any]:
    held = read_structured(root / PROFILE)
    assert validate(held, "journal", root / PROFILE).ok
    return held


def _digest(root: Path, key: str) -> str:
    held = _held(root)
    return journal_rules.rule_digest(
        key, journal_rules._stated(key, journal_rules.rules_of(held)[key]),
        held["quotes"].get(key))  # fmt: skip


# ----------------------------------------------------------------------------- confirming


def test_a_rule_an_agent_filled_is_confirmed_as_it_stands(paper, capsys) -> None:
    before = _text(paper)
    said = _run(paper, capsys, "--confirm", "limits.abstract_words", "--as", WHO)
    rule = _rule(said, "limits.abstract_words")
    assert rule["state"] == "confirmed" and rule["person"] == {
        "says": "confirmed", "by": WHO, "on": TODAY, "stands": True, "of": None}  # fmt: skip
    assert said["wrote"] == [{"what": "profile", "path": PROFILE.as_posix()}]
    # The file has the one entry more, and every line it had.
    assert _text(paper) == before + (
        "\nconfirmed:\n  limits.abstract_words: {by: 'Ada Example', read_on: 2027-01-09, sha256: "
        + paper_edit.written(rule["sha256"]) + "}\n")  # fmt: skip
    assert _held(paper)["confirmed"]["limits.abstract_words"]["sha256"] == rule["sha256"]
    assert {one["state"] for one in said["rules"] if one["rule"] != "limits.abstract_words"} == {
        "unconfirmed", "open"}  # fmt: skip


def test_a_second_rule_goes_under_the_first_and_the_same_again_writes_nothing(
    paper, capsys
) -> None:
    for key in ("limits.abstract_words", "references"):
        _run(paper, capsys, "--confirm", key, "--as", WHO)
    assert list(_held(paper)["confirmed"]) == ["limits.abstract_words", "references"]
    before = _text(paper)
    said = _run(paper, capsys, "--confirm", "references", "--as", f"  {WHO} ")
    assert said["wrote"] == [] and _text(paper) == before
    # Another person's word takes the place of the first's.
    said = _run(paper, capsys, "--confirm", "references", "--as", "Bo Example")
    assert _rule(said, "references")["person"]["by"] == "Bo Example"
    assert _text(paper).count("Ada Example") == 1


def test_a_value_and_its_words_are_put_right_where_they_stand(paper, capsys) -> None:
    _change(paper, ("  abstract_words: 300\n", "  abstract_words: 250  # of the abstract alone\n"),
            ("not exceed 300 words", "be short"))  # fmt: skip
    before = _text(paper)
    said = _run(paper, capsys, "--confirm", "limits.abstract_words", "--value", "300", "--quote",
                "Abstracts should not  exceed\n300 words.", "--as", WHO)  # fmt: skip
    rule = _rule(said, "limits.abstract_words")
    assert (rule["state"], rule["value"], rule["quote"]) == (
        "confirmed", 300, "Abstracts should not exceed 300 words.")  # fmt: skip
    kept = _text(paper).split("\nconfirmed:")[0]
    assert kept == before.replace("250  # of", "300  # of").replace(
        '"Abstracts should be short."', "'Abstracts should not exceed 300 words.'")  # fmt: skip


#: What a person types for each rule a person is asked about, on the page `SAYS`, and what the
#: profile then has.
TYPED: dict[str, tuple[tuple[str, ...], str, object]] = {
    "limits.abstract_words": (("150",), "at most 150 words in its abstract", 150),
    "limits.main_text_words": (("1,500",), "1,500 words in the main text", 1500),
    "limits.total_words": (("2 500",), "no longer than 2,500 words in all", 2500),
    "limits.title_characters": (("120",), "at most 120 characters long", 120),
    "limits.references": (("15",), "cites up to 15 references", 15),
    "limits.figures": (("2",), "It has two figures", 2),
    "limits.tables": (("1",), "two figures and one table", 1),
    "limits.display_items": (("3",), "one table, three in all", 3),
    "limits.keywords": (("6",), "Give four to six keywords", 6),
    "limits.authors": (("8",), "at most eight authors", 8),
    "structure.required_sections": (("Aim", "Methods", "Findings"),
                                    "the headings Aim, Methods and Findings",
                                    ["Aim", "Methods", "Findings"]),
    "structure.abstract_structured": (("Yes",), "The abstract is structured", True),
    "structure.abstract_headings": (("Purpose", "Outcome"), "under Purpose and Outcome",
                                    ["Purpose", "Outcome"]),
    "structure.abstract_title": (("Summary",), "and is headed Summary", "Summary"),
    "required_statements.funding": (("Funding",), "Say who paid for the work", "funding"),
    "required_statements.competing-interests": (
        ("Competing interests or Conflicts of interest",), "Say what interests each author has",
        "competing-interests"),
    "required_statements.data-availability": (("Data availability",), "Say where the data are",
                                              "data-availability"),
    "required_statements.ethics": (("Ethics",), "the approval of an ethics committee", "ethics"),
    "required_statements.consent": (("Consent",), "the consent of the persons", "consent"),
    "required_statements.author-contributions": (("Contributors",), "who did what under "
                                                 "Contributors", "author-contributions"),
    "required_statements.trial-registration": (("Trial registration",),
                                               "the registration number of a trial",
                                               "trial-registration"),
    "required_statements.use-of-ai": (("Use of AI or Declaration of AI",),
                                      "under Use of AI or Declaration of AI", "use-of-ai"),
    "submission.main_document": (("docx", ".PDF"), "a Word file or in PDF", ["docx", "pdf"]),
    "references": (("Harvard", "not-numbered"), "Cite in the Harvard style",
                   {"style_name": "Harvard", "numbered": False}),
    "english_variant": (("en-us",), "Write in American English", "en-US"),
    "reporting_guidelines": (("STROBE",), "Follow the STROBE checklist", ["STROBE"]),
    "blinding": (("double",), "Review is double-blind", "double"),
    "boxes.highlights": (
        ("items_min=3", "items_max = 5", "item_max_chars=85", "required=yes"),
        "Every paper has three to five highlights, each of at most 85 characters",
        {"id": "highlights", "heading": "^highlights$", "items_min": 3, "items_max": 5,
         "item_max_chars": 85, "required": True}),
    "boxes.key-points": (
        ("headings=Question", "headings=Answer", "max_words=90"),
        "The key points, under Question and Answer, are no longer than 90 words",
        {"id": "key-points", "heading": "^key points$", "max_words": 90,
         "headings": ["Question", "Answer"]}),
    "boxes.research-in-context": (
        ("heading=Research in context", "max_words=250", "file=Separate"),
        "Research in context takes up to 250 words",
        {"id": "research-in-context", "heading": "^Research in context$", "max_words": 250,
         "file": "separate"}),
    "boxes.plain-language-summary": (
        ("required=no",), "A plain language summary is welcome",
        {"id": "plain-language-summary", "heading": "^plain[- ]language summary$",
         "required": False}),
    "graphical_abstract.required": (("yes",), "The graphical abstract must be sent", True),
    "graphical_abstract.width_px": (("1,200",), "Draw it 1,200 pixels wide", 1200),
    "graphical_abstract.height_px": (("675",), "and 675 pixels high", 675),
    "graphical_abstract.min_width_px": (("800",), "never smaller than 800 by 450 pixels", 800),
    "graphical_abstract.min_height_px": (("450",), "never smaller than 800 by 450 pixels", 450),
    "graphical_abstract.aspect_ratio": (("16 by 9",), "its sides are as 16:9", "16:9"),
    "graphical_abstract.min_dpi": (("300",), "it has 300 dpi or more", 300),
    "graphical_abstract.formats": (("PNG", ".tiff"), "Save it in PNG or TIFF", ["png", "tiff"]),
    "graphical_abstract.max_file_mb": (("2,5",), "in 2.5 MB at most", 2.5),
    "graphical_abstract.max_words": (("40",), "no more than 40 words", 40),
    "graphical_abstract.max_labels": (("6",), "40 words and six labels", 6),
    "graphical_abstract.alt_text_max_chars": (("250",), "Describe it in 250 characters", 250),
    "graphical_abstract.min_text_pt": (("8.0",), "Its letters are of 8 points", 8),
    "figures.formats": (("eps", "TIFF"), "Send each figure in EPS or TIFF", ["eps", "tiff"]),
    "figures.min_dpi": (("halftone=300", "combination=600", "line_art=1,200"),
                        "Photographs need 300 dpi, mixed art 600 and line art 1,200",
                        {"halftone": 300, "combination": 600, "line_art": 1200}),
    "figures.max_dpi": (("2400",), "Nothing goes over 2,400 dpi", 2400),
    "figures.widths_mm": (("85", "175"), "A figure is 8.5 cm or 17.5 cm wide", [85, 175]),
    "figures.max_height_mm": (("230",), "and 230 mm high at most", 230),
    "figures.max_file_mb": (("20",), "A file has at most 20 MB", 20),
    "figures.min_text_pt": (("7",), "Letters are of 7 points or more", 7),
    "figures.min_line_pt": (("0.5",), "lines of half a point, 0.5 pt", 0.5),
    "figures.legend_words": (("300",), "A legend has up to 300 words", 300),
    "figures.alt_text": (("Requested",), "Alternative text is asked for", "requested"),
    "figures.alt_text_max_chars": (("150",), "asked for, in 150 characters", 150),
    "figures.print": (("greyscale",), "Figures are printed in grey", "greyscale"),
    "figures.applies_from": (("acceptance",), "applies once a paper is accepted", "acceptance"),
}  # fmt: skip


def test_each_rule_is_written_from_nothing_as_a_person_types_it(begun, capsys) -> None:
    """Every rule of the list, one after the other, in a profile that has none: the profile stays
    valid, G4 finds nothing of the quotes, and each is confirmed at the end."""
    assert set(TYPED) == set(journal_rules.ASKED)
    first = _text(begun)
    for key, (typed, quote, value) in TYPED.items():
        values = [word for one in typed for word in ("--value", one)]
        said = _run(begun, capsys, "--confirm", key, *values, "--quote", quote, "--as", WHO)
        rule = _rule(said, key)
        assert (rule["state"], rule["quote"], rule["times"]) == ("confirmed", quote, 1), key
        if key.startswith("required_statements."):
            assert rule["value"]["id"] == value
            assert "The journal asks for it" in rule["value"]["why"]
        else:
            assert rule["value"] == value, key
    assert {one["state"] for one in said["rules"]} == {"confirmed"}
    assert _rule(said, "required_statements.use-of-ai")["value"]["kind"] == "ai_use"
    project, _ = load_project(begun)
    assert [one.code for one in check_journal(project).findings
            if one.code.startswith(("journal-quote", "journal-rule", "journal-page"))] == []
    assert check_rules_confirmed(project, "submission").findings == ()
    assert _text(begun).startswith(first), "each line of the profile as it was begun"


def test_the_template_s_empty_blocks_are_filled_and_keep_the_comment_beside_them(
    begun, capsys
) -> None:
    with (begun / PROFILE).open("ab") as out:
        out.write(b"limits: {}  # none yet\nquotes: {}\n# of the rest\nmanual: [] # nor here\n")
    before = _text(begun)
    _run(begun, capsys, "--confirm", "limits.figures", "--value", "2", "--quote",
         "It has two figures", "--as", WHO)  # fmt: skip
    _run(begun, capsys, "--confirm", "manual", "--value", "who pays", "--quote",
         "Say who paid for the work", "--as", WHO)  # fmt: skip
    assert _text(begun).split("\nconfirmed:")[0] == before.replace(
        "limits: {}  # none yet\nquotes: {}\n",
        "limits:  # none yet\n  figures: 2\nquotes:\n  limits.figures: 'It has two figures'\n",
    ).replace("manual: [] # nor here\n", "manual: # nor here\n  - rule: 'who pays'\n"
              "    quote: 'Say who paid for the work'\n")  # fmt: skip
    for key, *more in (("limits.figures",), ("manual", "--value", "who pays")):
        _run(begun, capsys, "--take-out", key, *more)
    assert _text(begun).rstrip("\n") == before.rstrip("\n")


def test_a_statement_s_pattern_finds_the_heading_and_another_of_it_is_put_right_in_place(
    paper, capsys
) -> None:
    before = _text(paper)
    said = _run(paper, capsys, "--confirm", "required_statements.funding", "--value",
                "Funding or Sources of support", "--as", WHO)  # fmt: skip
    assert _rule(said, "required_statements.funding")["value"]["id"] == "funding"
    assert [one["id"] for one in _held(paper)["required_statements"]] == [
        "data-availability", "funding", "competing-interests"]  # fmt: skip
    changed = [line for line in before.splitlines() if line not in _text(paper).splitlines()]
    assert changed == ["    pattern: '(?im)^#+\\s*funding'",
                       '    why: "Funding must be declared, including when there was none."']


def test_the_style_s_file_is_not_the_person_s_word_and_is_left(paper, capsys) -> None:
    _change(paper, ("  numbered: true\n", "  numbered: true\n  csl: vancouver\n"))
    _run(paper, capsys, "--confirm", "references", "--value", "Harvard", "--as", WHO)
    assert _held(paper)["references"] == {"style_name": "Harvard", "csl": "vancouver"}
    _run(paper, capsys, "--take-out", "references")
    held = _held(paper)
    assert held["references"] == {"csl": "vancouver"} and "references" in held["quotes"]


def test_whether_the_style_numbers_is_kept_with_its_name_and_goes_with_another(
    paper, capsys
) -> None:
    """What is not given is as the profile has it, and the line says all that is there."""

    def confirm(*values: str) -> str:
        given = [word for value in values for word in ("--value", value)]
        capsys.readouterr()
        assert main(["journal", str(paper), "--confirm", "references", *given, "--as", WHO]) == 0
        return capsys.readouterr().out

    assert _held(paper)["references"] == {"style_name": "Vancouver", "numbered": True}
    assert "references vancouver, numbered, confirmed by" in confirm("vancouver")
    assert _held(paper)["references"] == {"style_name": "vancouver", "numbered": True}
    said = confirm("not-numbered")
    assert "references vancouver, not numbered" in said and "place of vancouver, numbered" in said
    assert _held(paper)["references"] == {"style_name": "vancouver", "numbered": False}
    said = confirm("Harvard")
    assert "references Harvard, confirmed" in said and "place of vancouver, not numbered" in said
    assert _held(paper)["references"] == {"style_name": "Harvard"}


@pytest.mark.parametrize(
    ("words", "code", "says"),
    [
        (("limits.abstract_words", "--value", "250"), "quote", "does not say 250"),
        (("limits.abstract_words", "--quote", "should not exceed"), "quote", "does not say 300"),
        (("limits.abstract_words", "--quote", "300 words"), "quote", "is 2 word(s)"),
        (("limits.abstract_words", "--quote", "Abstracts have up to 300 words"), "quote",
         "on none of the stored pages"),
        (("limits.abstract_words", "--quote", " "), "quote", "give the sentence that states it"),
        (("limits.abstract_words", "--value", "about 300"), "value", "'about 300' is not"),
        (("limits.abstract_words", "--value", "0"), "value", "a whole number from 1"),
        (("limits.abstract_words", "--value", " "), "value", "is given no value"),
        (("limits.abstract_words", "--value", "300", "--value", "2"), "value", "takes one --value"),
        (("limits.keywords",), "value", "the profile states no limits.keywords"),
        (("limits.keywords", "--value", "5"), "quote", "give the sentence that states it"),
        (("limits.pages",), "rule", "is not a rule this command writes"),
        # A variable that holds nothing is no rule, and does not begin the questions.
        (("",), "rule", "is not a rule this command writes"),
        (("structure.required_sections", "--value", "Aim", "--value", "aim"), "value", "twice"),
        (("structure.abstract_structured", "--value", "maybe"), "value", "is yes or no"),
        (("submission.main_document", "--value", "pages"), "value", "is one of pdf, docx"),
        (("english_variant", "--value", "British"), "value", "is one of"),
        (("references", "--value", "Vancouver", "--value", "Harvard"), "value", "once"),
        (("submission.main_document", "--value", "pdf", "--quote", "Cite no more than 50"),
         "quote", "names PDF"),
        (("limits.abstract_words", "--as", "gpt-5.1"), "person", "is a model's name"),
        (("limits.abstract_words", "--as", " "), "person", "names nobody"),
        (("limits.abstract_words", "--agreed", "0" * 64), "changed", "is not what it was"),
        (("limits.keywords", "--agreed", "0" * 64), "changed", "is not what it was"),
        (("limits.abstract_words", "--quote", "Abstracts\u0007 should not exceed 300 words."),
         "value", "U+0007"),
        (("manual", "--value", "cover letter", "--quote", "Send two letters please"), "quote",
         "on none of the stored pages"),
        (("manual", "--value", " ", "--quote", "Send a cover letter"), "value", "in your words"),
    ],
)  # fmt: skip
def test_what_is_not_a_rule_of_the_page_is_refused_and_nothing_is_written(
    paper, capsys, words: tuple[str, ...], code: str, says: str
) -> None:
    before = _text(paper)
    named = () if "--as" in words else ("--as", WHO)
    said = _run(paper, capsys, "--confirm", *words, *named, ends=2)
    assert said["error"]["code"] == code and says in said["error"]["says"]
    assert _text(paper) == before
    assert validate(said, "journal-rules", paper).ok


def test_words_of_a_page_that_is_not_here_say_which_is_missing(paper, capsys) -> None:
    (paper / PAGE).unlink()
    said = _run(paper, capsys, "--confirm", "limits.abstract_words", "--as", WHO, ends=2)
    assert said["error"]["code"] == "quote" and "--store" in said["error"]["says"]
    said = _run(paper, capsys, "--no-rule", "limits.keywords", "--as", WHO, ends=2)
    assert said["error"]["code"] == "refused" and PAGE.as_posix() in said["error"]["says"]


@pytest.mark.parametrize(
    ("said", "count"),
    [("300 words", 2), ("not exceed 300", 3), ("Up to 3,500 words.", 4), ("a-b c", 3), ("...", 0),
     ("L'abstract n'excède pas", 3), ("摘要不超过300字", 7), ("要旨は300語", 5), ("300語", 2),
     ("5 tables; 2 figures", 4)],
)  # fmt: skip
def test_the_words_of_a_quote_are_counted_in_a_script_without_spaces_too(
    said: str, count: int
) -> None:
    assert journal_confirm._count(said) == count


def test_a_rule_that_changed_since_it_was_shown_is_not_confirmed(paper, capsys) -> None:
    shown = _rule(_run(paper, capsys), "limits.references")["sha256"]
    _change(paper, ("  references: 50\n", "  references: 40\n"),
            ("no more than 50 ref", "no more than 40 ref"))  # fmt: skip
    said = _run(paper, capsys, "--confirm", "limits.references", "--as", WHO, "--agreed", shown,
                ends=2)  # fmt: skip
    assert said["error"]["code"] == "changed"
    # Put back, it is the rule that was shown.
    _change(paper, ("  references: 40\n", "  references: 50\n"),
            ("no more than 40 ref", "no more than 50 ref"))  # fmt: skip
    said = _run(paper, capsys, "--confirm", "limits.references", "--as", WHO, "--agreed", shown)
    assert _rule(said, "limits.references")["state"] == "confirmed"


def test_anyone_who_gives_a_name_may_say_so_and_not_only_an_author(paper, capsys) -> None:
    """Basile, 2027-01-01."""
    who = "Chidi Librarian"
    assert who not in (paper / "authors.yaml").read_text(encoding="utf-8")
    said = _run(paper, capsys, "--confirm", "limits.tables", "--as", who)
    assert _rule(said, "limits.tables")["person"]["by"] == who


# ------------------------------------------------------------- none on the page, and open again


def test_a_rule_the_pages_do_not_have_is_taken_out_and_said_to_be_none(paper, capsys) -> None:
    _change(paper, ("  figures: 4\n", "  figures: 4  # of colour or not\n"))
    _run(paper, capsys, "--confirm", "limits.figures", "--as", WHO)
    capsys.readouterr()
    assert main(["journal", str(paper), "--no-rule", "limits.figures", "--as", WHO]) == 0
    out = capsys.readouterr().out
    assert "limits.figures: none on the journal's pages" in out and "taken out: 4" in out
    held = _held(paper)
    assert "figures" not in held["limits"] and "limits.figures" not in held["quotes"]
    assert "confirmed" not in held and "confirmed" not in _text(paper)
    assert "\n  # of colour or not\n" in _text(paper), "the author's comment stays"
    entry = held["no_rule"]["limits.figures"]
    assert (entry["by"], str(entry["read_on"])) == (WHO, TODAY) and "quote" not in entry
    said = _run(paper, capsys)
    assert _rule(said, "limits.figures")["state"] == "none"
    # The page read again and other: the rule is open until somebody looks again.
    (paper / PAGE).write_text(
        (paper / PAGE).read_text(encoding="utf-8") + "\nSix figures at most.\n", encoding="utf-8")
    assert _rule(_run(paper, capsys), "limits.figures")["state"] == "open"


def test_none_is_said_in_the_page_s_words_and_a_rule_found_later_takes_its_place(
    paper, capsys
) -> None:
    (paper / PAGE).write_text(
        (paper / PAGE).read_text(encoding="utf-8")
        + "\nThere is no limit to the number of keywords. Give up to 9 of them online.\n",
        encoding="utf-8")  # fmt: skip
    said = _run(paper, capsys, "--no-rule", "limits.keywords", "--as", WHO, "--quote",
                "no limit to the number of keywords")  # fmt: skip
    rule = _rule(said, "limits.keywords")
    assert (rule["state"], rule["quote"], rule["times"]) == (
        "none", "no limit to the number of keywords", 1)  # fmt: skip
    before = _text(paper)
    assert _run(paper, capsys, "--no-rule", "limits.keywords", "--as", WHO, "--quote",
                "no limit to the number of keywords")["wrote"] == []  # fmt: skip
    refused = _run(paper, capsys, "--no-rule", "limits.keywords", "--as", WHO, "--quote",
                   "as many keywords as you like", ends=2)  # fmt: skip
    assert refused["error"]["code"] == "quote" and _text(paper) == before
    said = _run(paper, capsys, "--confirm", "limits.keywords", "--value", "9", "--quote",
                "Give up to 9 of them online", "--as", WHO)  # fmt: skip
    assert _rule(said, "limits.keywords")["state"] == "confirmed"
    assert "no_rule" not in _held(paper)


def test_a_rule_taken_out_is_open_and_the_rest_of_the_file_is_as_it_was(paper, capsys) -> None:
    before = _text(paper)
    _run(paper, capsys, "--confirm", "structure.required_sections", "--as", WHO)
    said = _run(paper, capsys, "--take-out", "structure.required_sections")
    assert _rule(said, "structure.required_sections")["state"] == "open"
    assert _held(paper)["structure"] == {}
    gone = ("structure:\n  required_sections:\n    - Introduction\n    - Methods\n    - Results\n"
            "    - Discussion\n")
    words = ("  structure.required_sections: >-\n    Organise the article under the headings "
             "Introduction, Methods, Results and Discussion.\n")
    assert before.count(gone) == before.count(words) == 1
    assert _text(paper).rstrip("\n") == before.replace(gone, "structure: {}\n").replace(
        words, "").rstrip("\n")  # fmt: skip
    again = _run(paper, capsys, "--take-out", "structure.required_sections")
    assert again["wrote"] == []
    # Words left behind by a rule taken out by hand go too.
    _change(paper, ("  figures: 4\n", ""))
    assert _run(paper, capsys, "--take-out", "limits.figures")["wrote"] != []
    assert "limits.figures" not in _held(paper)["quotes"]


def test_every_rule_can_be_taken_out_and_the_profile_stays_one(begun, capsys) -> None:
    for key, (typed, quote, _value) in TYPED.items():
        values = [word for one in typed for word in ("--value", one)]
        assert main(["journal", str(begun), "--confirm", key, *values, "--quote", quote, "--as",
                     WHO]) == 0  # fmt: skip
    for key in TYPED:
        said = _run(begun, capsys, "--take-out", key)
        assert _rule(said, key)["state"] == "open", key
        _held(begun)
    held = _held(begun)
    assert held["quotes"] == held["limits"] == held["structure"] == held["references"] == {}
    assert held["required_statements"] == []
    assert not {"confirmed", "no_rule", "submission", "blinding", "boxes", "graphical_abstract"
                } & set(held)  # fmt: skip
    # Where the rules of the figures' files were read is no rule, and stays.
    assert held["figures"] == {"source_url": "https://example.invalid/brief", "read_on": TODAY,
                               "confirmed": True}  # fmt: skip


# ------------------------------------------------------------------------------- `manual`


def test_a_rule_no_check_reads_is_kept_in_the_person_s_words(paper, capsys) -> None:
    quote = "Send a cover letter of no more than one page"
    said = _run(paper, capsys, "--confirm", "manual", "--value", "one page of letter", "--quote",
                quote, "--as", WHO)  # fmt: skip
    assert [one["rule"] for one in said["manual"]] == ["cover letter", "one page of letter"]
    held = _held(paper)["manual"]
    assert held[1] == {"rule": "one page of letter", "quote": quote}
    assert WHO not in _text(paper), "its sign-off is the corresponding author's, of all of them"
    longer = quote + " with every submission"
    _run(paper, capsys, "--confirm", "manual", "--value", "one page of letter", "--quote", longer,
         "--as", WHO)  # fmt: skip
    assert _held(paper)["manual"][1]["quote"] == longer
    for rule in ("cover letter", "one page of letter"):
        said = _run(paper, capsys, "--take-out", "manual", "--value", rule)
    assert said["manual"] == [] and _held(paper)["manual"] == []
    said = _run(paper, capsys, "--take-out", "manual", "--value", rule, ends=2)
    assert said["error"]["code"] == "value" and "it has none" in said["error"]["says"]


# ------------------------------------------------------------------- at a terminal, one by one


@pytest.fixture
def answers(monkeypatch: pytest.MonkeyPatch):
    """Somebody at the terminal who gives these answers, and how each was asked."""
    asked: list[str] = []

    def there(*given: str | None) -> list[str]:
        left = list(given)

        def answer(prompt: str) -> str | None:
            asked.append(prompt)
            return left.pop(0)

        monkeypatch.setattr("manuscript_guard.deposit.remote.command.ask_at_terminal", answer)
        return asked

    return there


def test_at_a_terminal_each_unconfirmed_rule_is_asked_about_and_there_is_no_all(
    paper, answers, capsys
) -> None:
    _run(paper, capsys, "--confirm", "limits.main_text_words", "--as", WHO)
    asked = answers("y", "all", "", "YES", "", "", "q")
    capsys.readouterr()
    assert main(["journal", str(paper), "--confirm", "--as", WHO]) == 0
    out = capsys.readouterr().out
    assert len(asked) == 7 and "all" not in " ".join(asked)
    # Of a statement, what the paper is held to is the heading looked for, and is shown.
    assert "The paper is searched for: (?im)^#+\\s*funding" in out
    assert "1 of 11: limits.abstract_words" in out and "The profile: 300" in out
    assert "The page, demo-journal.txt, line 9:" in out
    assert "    > Abstracts should not exceed 300 words." in out
    assert "      The main text, from the Introduction" in out, "the lines around it"
    assert "2 of 11 confirmed by Ada Example" in out
    assert list(_held(paper)["confirmed"]) == [
        "limits.main_text_words", "limits.abstract_words", "limits.tables"]  # fmt: skip


def test_at_a_terminal_the_person_is_shown_all_they_are_asked_about(
    paper, answers, capsys
) -> None:
    """A page can be stored with a paragraph on a line, and the sentence far into it."""
    page, quote = paper / PAGE, "Abstracts should not exceed 300 words."
    text = page.read_text(encoding="utf-8")
    assert text.count(quote) == 1
    page.write_text(text.replace(quote, "Before it. " * 60 + quote + " After it." * 60),
                    encoding="utf-8")  # fmt: skip
    headings = [f"Heading number {one}" for one in range(40)]
    _change(paper, ("  required_sections:\n",
                    "".join(["  required_sections:\n", *(f"    - {one}\n" for one in headings)])))
    answers(*["n"] * 12)
    assert main(["journal", str(paper), "--confirm", "--as", WHO]) == 0
    out = capsys.readouterr().out
    first = out[: out.index("\n2 of ")]
    assert f'  Its words: "{quote}"' in first
    (line,) = [line for line in first.splitlines() if line.startswith("    > ")]
    assert quote in line and line.startswith("    > \u2026") and line.endswith("\u2026")
    assert len(line) < 400, "and the rest of the paragraph is cut around it"
    assert all(one in out for one in headings), "a long value is whole"


def test_at_a_terminal_a_rule_whose_words_are_nowhere_is_shown_and_not_asked(
    paper, answers, capsys
) -> None:
    _change(paper, ("Cite no more than 50 references.", "Cite at most 50 works."))
    asked = answers(*["n"] * 11)
    assert main(["journal", str(paper), "--confirm", "--as", WHO]) == 0
    out = capsys.readouterr().out
    assert len(asked) == 11 and 'Its words: "Cite at most 50 works."' in out
    assert "Not asked: its words are on no page" in out and "0 of 12 confirmed" in out
    assert "confirmed" not in _held(paper)


def test_a_rule_changed_while_it_is_asked_about_is_not_confirmed(
    paper, monkeypatch, capsys
) -> None:
    def answer(_prompt: str) -> str:
        if "  abstract_words: 300\n" in _text(paper):
            _change(paper, ("  abstract_words: 300\n", "  abstract_words: 200\n"))
            return "y"
        return "q"

    monkeypatch.setattr("manuscript_guard.deposit.remote.command.ask_at_terminal", answer)
    assert main(["journal", str(paper), "--confirm", "--as", WHO]) == 0
    assert "not confirmed: limits.abstract_words is not what it was" in capsys.readouterr().out
    assert "confirmed" not in _held(paper)


def test_with_nobody_at_the_terminal_a_rule_has_to_be_named(paper, capsys) -> None:
    before = _text(paper)
    assert main(["journal", str(paper), "--confirm", "--as", WHO]) == 2
    assert "nobody is at a terminal" in capsys.readouterr().err and _text(paper) == before
    assert main(["journal", str(paper), "--confirm", "--as", "claude-opus-5-6"]) == 2
    assert "is a model's name" in capsys.readouterr().err


def test_when_every_rule_is_confirmed_there_is_nothing_to_ask(begun, capsys) -> None:
    assert main(["journal", str(begun), "--confirm", "--as", WHO]) == 0
    assert "is confirmed" in capsys.readouterr().out


# ---------------------------------------------------------------------------- the options


@pytest.mark.parametrize(
    ("words", "says"),
    [
        (("--confirm", "limits.tables"), "with --as"),
        (("--no-rule", "limits.tables"), "with --as"),
        (("--confirm", "--as", WHO), "--json is for one rule"),
        (("--confirm", "--as", WHO, "--value", "3"), "--value is for one rule"),
        (("--value", "3"), "--value goes with"),
        (("--take-out", "limits.tables", "--value", "3"), "--value goes with"),
        (("--quote", "three tables"), "--quote goes with"),
        (("--take-out", "limits.tables", "--quote", "x"), "--quote goes with"),
        (("--as", WHO), "--as goes with"),
        (("--take-out", "limits.tables", "--as", WHO), "--as goes with"),
        (("--agreed", "0" * 64), "--agreed goes with"),
        (("--confirm", "manual", "--as", WHO), "--confirm manual takes"),
        (("--confirm", "manual", "--as", WHO, "--value", "a", "--quote", "b", "--agreed", "0"),
         "not for manual"),
        (("--take-out", "manual"), "--take-out manual takes"),
        (("--confirm", "limits.tables", "--no-rule", "limits.tables", "--as", WHO), "one at a"),
        (("--confirm", "limits.tables", "--as", WHO, "--store", "x.html"), "one at a time"),
        (("--take-out", "limits.tables", "--template", "x"), "one at a time"),
    ],
)  # fmt: skip
def test_options_that_do_not_go_together_are_refused(
    paper, capsys, words: tuple[str, ...], says: str
) -> None:
    before = _text(paper)
    said = _run(paper, capsys, *words, ends=2)
    assert said["error"]["code"] == "options" and says in said["error"]["says"]
    assert _text(paper) == before


# ---------------------------------------------------------------- a profile it cannot write


@pytest.mark.parametrize(
    ("old", "new", "says"),
    [
        ("limits:\n", "limits: &most\n", "anchor"),
        ("limits:\n  abstract_words: 300\n  main_text_words: 3500\n  references: 50\n  figures: 4\n"
         "  tables: 4\n", "limits: {abstract_words: 300, main_text_words: 3500}\n",
         "between braces"),
        ("blinding: open\n", "blinding: open\nblinding: open\n", "twice"),
        ("reporting_guidelines:\n  - DEMO-OBS\n", "reporting_guidelines: 4\n", "DEMO-OBS"),
    ],
)  # fmt: skip
def test_a_profile_that_cannot_be_written_safely_is_left_as_it_was(
    paper, capsys, old: str, new: str, says: str
) -> None:
    with (paper / PROFILE).open("ab") as out:
        out.write(b"blinding: open\n")
    _change(paper, (old, new))
    before = _text(paper)
    said = _run(paper, capsys, "--confirm", "limits.keywords", "--value", "4", "--quote",
                "no more than four figures", "--as", WHO, ends=2)  # fmt: skip
    assert said["error"]["code"] in ("refused", "profile") and "`set`" not in said["error"][
        "says"]  # fmt: skip
    assert _text(paper) == before
    if says != "DEMO-OBS":
        assert says in said["error"]["says"], said["error"]


def test_a_profile_outside_the_project_is_not_written(paper, tmp_path, capsys) -> None:
    away = tmp_path / "shared"
    shutil.move(paper / PROFILES, away)
    named, paper_yaml = (away / "demo-journal").as_posix(), paper / "paper.yaml"
    paper_yaml.write_text(paper_yaml.read_text(encoding="utf-8").replace(
        "target_journal: demo-journal", f"target_journal: {named}"), encoding="utf-8")  # fmt: skip
    before = (away / "demo-journal.yaml").read_bytes()
    said = _run(paper, capsys, "--take-out", "limits.tables", ends=2)
    assert said["error"]["code"] == "refused"
    assert (away / "demo-journal.yaml").read_bytes() == before


def test_a_profile_saved_meanwhile_is_not_written_over(paper, monkeypatch, capsys) -> None:
    real = journal_write.with_rule

    def slow(text: str, *given: Any, **words: Any) -> str:
        with (paper / PROFILE).open("a", encoding="utf-8") as out:
            out.write("# a line of the author's\n")
        return real(text, *given, **words)

    monkeypatch.setattr(journal_write, "with_rule", slow)
    before = _text(paper)
    said = _run(paper, capsys, "--confirm", "limits.tables", "--as", WHO, ends=2)
    assert said["error"]["code"] == "not-written"
    assert _text(paper).replace("\r\n", "\n") == before + "# a line of the author's\n"


def test_the_endings_of_the_lines_and_the_byte_order_mark_are_kept(paper, capsys) -> None:
    whole = ("\ufeff" + _text(paper)).replace("\n", "\r\n")
    (paper / PROFILE).write_bytes(whole.encode("utf-8"))
    _run(paper, capsys, "--confirm", "limits.tables", "--as", WHO)
    _run(paper, capsys, "--no-rule", "limits.figures", "--as", WHO)
    done = _text(paper)
    assert done.startswith("\ufeff") and done.count("\n") == done.count("\r\n")


# ----------------------------------------------------------------------- what G4 then says


def test_the_rules_nobody_confirmed_are_named_in_one_note_and_warned_of_at_submission(
    paper, capsys
) -> None:
    """A note while the paper is written, a warning at submission, never a failure (Basile,
    2027-01-01)."""
    project, _ = load_project(paper)
    for stage in STAGES:
        (found,), _held_back = apply_stage(check_rules_confirmed(project, stage), stage)[
            0].findings, None
        assert found.code == CODE and found.severity != FAIL
        assert found.severity == ("warn" if stage == "submission" else "info"), stage
    assert "12 rule(s) of the demo-journal profile: limits.abstract_words" in str(found.message)
    assert "limits.keywords" not in str(found.message), "it states none"
    _run(paper, capsys, "--confirm", "limits.abstract_words", "--as", WHO)
    before = found
    (found,) = check_rules_confirmed(load_project(paper)[0], "drafting").findings
    assert "11 rule(s)" in str(found.message) and "abstract_words" not in str(found.message)
    # It is the same finding, of the same profile, with one rule less.
    assert found.subject == before.subject == "demo-journal"


def test_the_note_is_that_of_the_rules_shown_as_unconfirmed(paper, capsys) -> None:
    """The note and `journal --json` never disagree on which rules those are."""
    _run(paper, capsys, "--confirm", "references", "--as", WHO)
    _run(paper, capsys, "--confirm", "limits.tables", "--as", WHO)
    _change(paper, ("  tables: 4\n", "  tables: 3\n"))
    shown = [one["rule"] for one in _run(paper, capsys)["rules"] if one["state"] == "unconfirmed"]
    held = _held(paper)
    assert journal_rules.unconfirmed(held) == shown and "limits.tables" in shown


def test_a_paper_with_no_journal_or_no_profile_has_no_note(paper) -> None:
    (paper / PROFILE).unlink()
    assert check_rules_confirmed(load_project(paper)[0], "submission").findings == ()


def test_a_rule_confirmed_is_held_to_its_page_as_any_other(paper, capsys) -> None:
    """A person's word takes nothing of what G4 checks away."""
    _run(paper, capsys, "--confirm", "limits.tables", "--as", WHO)
    page = (paper / PAGE).read_text(encoding="utf-8")
    (paper / PAGE).write_text(page.replace("four tables", "two tables"), encoding="utf-8")
    codes = {one.code for one in check_journal(load_project(paper)[0]).findings}
    assert "journal-quote-not-on-page" in codes
    assert pages_of(load_project(paper)[0], "demo-journal", _held(paper))
