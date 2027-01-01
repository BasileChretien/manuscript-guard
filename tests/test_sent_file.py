"""`respond --open --sent <file>`: a round opened from the document the journal received, and its
claims of new words held to that document as it is printed.

Whether a sentence is new against a printed text is `gates/as_sent.py`'s, and its cases are at
the end. Every document here is invented.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml
from test_audit import make_docx, para

from manuscript_guard.cli import main
from manuscript_guard.contracts import load_project
from manuscript_guard.findings import FAIL, INFO, WARN
from manuscript_guard.gates.as_sent import NEW, OLD, TYPED, UNSURE, newness
from manuscript_guard.gates.revision import check_revision, displays
from manuscript_guard.sent_copy import read_sent
from manuscript_guard.text.latex.printed import POINTER

OLD_SENTENCE = "Each record was read twice by hand."
CITED = "The class is known for it [@fictionalClassSignal2019]."
#: The same sentence as a journal prints it, and as it prints it once a work was added before.
PRINTED, RENUMBERED = "The class is known for it (4).", "The class is known for it (Smith 2019)."
FRESH = "A third reader settled what the first two read apart."
SUPPLEMENTARY = "The controls were drawn again after the letter."


def _write(root: Path, *sentences: str, file: str = "main.md") -> None:
    path = root / "manuscript" / file
    said = "\n\n".join(sentences)
    path.write_text(path.read_text(encoding="utf-8") + f"\n\n{said}\n", encoding="utf-8",
                    newline="\n")  # fmt: skip


def _word(folder: Path, *paragraphs: str, name: str = "As sent.docx") -> Path:
    return make_docx(folder / name, "".join(para(text) for text in paragraphs))


def _note(root: Path) -> Path:
    return root / "revision" / "round-1.yaml"


def _claims(root: Path, *claims: dict, response: str = "We have revised it.") -> None:
    document = yaml.safe_load(_note(root).read_text(encoding="utf-8"))
    document["reviewers"] = [{"id": "reviewer-1", "points": [
        {"id": "1.1", "comment": "Please say how.", "response": response,
         "changed": list(claims)}]}]  # fmt: skip
    _note(root).write_text(yaml.safe_dump(document, sort_keys=False, allow_unicode=True),
                           encoding="utf-8", newline="\n")  # fmt: skip


def _quotes(*quotes: str) -> list[dict]:
    return [{"kind": "text", "quote": quote} for quote in quotes]


def _said(root: Path, capsys) -> dict:
    capsys.readouterr()
    main(["respond", str(root), "--json"])
    (one,) = json.loads(capsys.readouterr().out)["rounds"]
    return one


def _found(root: Path, *, submission: bool = False) -> dict[str, str]:
    report = check_revision(load_project(root)[0], submission=submission)
    return {finding.code: finding.severity for finding in report.findings}


def _opened(root: Path, *files: Path) -> int:
    given = [x for file in files for x in ("--sent", str(file))]
    return main(["respond", str(root), "--open", *given])


@pytest.fixture
def sent(project: Path, tmp_path: Path) -> Path:
    """The paper once revised, its round opened from the Word file that was sent."""
    _write(project, OLD_SENTENCE, CITED, FRESH)
    assert _opened(project, _word(tmp_path, OLD_SENTENCE, PRINTED)) == 0
    return project


def test_a_round_keeps_the_text_of_the_file_that_was_sent(sent: Path, tmp_path: Path) -> None:
    note = yaml.safe_load(_note(sent).read_text(encoding="utf-8"))
    file = tmp_path / "As sent.docx"
    digest = hashlib.sha256(file.read_bytes()).hexdigest()
    assert note["submitted_from"] == [{"file": file.name, "format": "word", "sha256": digest}]
    assert note["submitted_files"] == {} and "submitted_paragraphs" not in note
    kept = sent / "revision" / "round-1" / "submitted"
    assert OLD_SENTENCE in (kept / "printed.md").read_text(encoding="utf-8")
    assert (kept / "manuscript.docx").read_bytes() == file.read_bytes()
    assert set(_found(sent)) == {"point-unanswered", "response-placeholder"}


def test_new_words_are_told_from_those_the_journal_received(sent: Path, capsys) -> None:
    _claims(sent, *_quotes(FRESH, OLD_SENTENCE, "A third reader settled"))
    first, second, third = _said(sent, capsys)["reviewers"][0]["points"][0]["claims"]
    assert first["findings"] == [] and first["unsure"] is None
    ((old,), (part,)) = second["findings"], third["findings"]
    assert old["code"] == "quoted-text-not-new" and "--sent" not in old["hint"]
    assert part["code"] == "quoted-text-in-part"


def test_what_differs_by_its_citation_alone_waits_for_an_author(sent: Path, capsys) -> None:
    _claims(sent, *_quotes(CITED))
    told = _said(sent, capsys)
    (claim,) = told["reviewers"][0]["points"][0]["claims"]
    assert claim["unsure"] == {"why": "printed", "filled": CITED, "nearest": PRINTED,
                               "finding": claim["unsure"]["finding"], "signed": None}  # fmt: skip
    assert [one["code"] for one in claim["findings"]] == ["quoted-text-unsure"]
    assert told["sent"]["files"] == ["As sent.docx"]
    assert _found(sent) == {"quoted-text-unsure": WARN}
    assert _found(sent, submission=True) == {"quoted-text-unsure": FAIL}


def test_an_author_is_shown_the_numbers_that_they_vouch_for(
    project: Path, tmp_path: Path, capsys
) -> None:
    """The claim's own quote holds a binding where the paper prints a number, and the word is
    kept for the number. A finding shows a part of so long a sentence alone."""
    value, number = "{{results.ror.point}}", displays(load_project(project)[0])["results.ror.point"]
    said = "The class is known for it, as " + "one report and " * 12 + "another said, with {}."
    _write(project, said.format(value))
    assert _opened(project, _word(tmp_path, said.format(number).replace("it, as", "it as"))) == 0
    _claims(project, *_quotes(said.format(value).replace(" and another", "\nand another")))
    (claim,) = _said(project, capsys)["reviewers"][0]["points"][0]["claims"]
    assert value in claim["quote"]
    assert claim["unsure"]["filled"] == said.format(number)
    assert claim["findings"][0]["context"] != claim["unsure"]["filled"]


def _signed(root: Path, capsys) -> int:
    (claim,) = _said(root, capsys)["reviewers"][0]["points"][0]["claims"]
    author = yaml.safe_load((root / "authors.yaml").read_text(encoding="utf-8"))["authors"][0]
    return main(["sign", str(root), "--finding", claim["unsure"]["finding"], "--as",
                 author["orcid"], "--note", "The old one cited less."])  # fmt: skip


def test_an_author_s_word_settles_it_until_the_sentence_or_the_file_changes(
    sent: Path, capsys
) -> None:
    _claims(sent, *_quotes(CITED))
    assert _signed(sent, capsys) == 0
    told = _said(sent, capsys)
    (claim,) = told["reviewers"][0]["points"][0]["claims"]
    assert claim["unsure"]["signed"]["by"] and claim["unsure"]["signed"]["on"]
    assert set(_found(sent, submission=True).values()) == {INFO}
    # The claim made again elsewhere is the same sentence's; another sentence is not.
    other = CITED.replace("known", "well known")
    _write(sent, other)
    _claims(sent, *_quotes(CITED, other))
    assert _found(sent, submission=True) == {"quoted-text-unsure": INFO}
    # The copy is what was signed against: with other words there, nothing is signed.
    kept = sent / "revision" / "round-1" / "submitted" / "printed.md"
    kept.write_text(kept.read_text(encoding="utf-8") + "\nMore.\n", encoding="utf-8", newline="\n")
    assert "submitted-copy-altered" in _found(sent, submission=True)


@pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")
def test_the_letter_in_word_is_a_draft_until_an_author_s_word_settles_it(
    sent: Path, capsys
) -> None:
    """Whatever the paper's stage, though before a submission the doubt is a warning alone."""
    _claims(sent, *_quotes(CITED))
    main(["respond", str(sent), "--word"])
    draft = "Draft, not to be sent: the check refuses 1 answer."
    assert draft in capsys.readouterr().out
    assert _signed(sent, capsys) == 0
    capsys.readouterr()
    assert main(["respond", str(sent), "--word"]) == 0
    said = capsys.readouterr().out
    assert "wrote " in said and "Draft" not in said


def test_new_words_of_the_supplement_are_held_to_its_own_file(
    project: Path, tmp_path: Path, capsys
) -> None:
    """The supplement often goes as a file of its own: with the paper's alone, a sentence of it
    is not told to be new; with both, it is, and an old one is found there."""
    _write(project, SUPPLEMENTARY, OLD_SENTENCE, file="supplementary/S2_controls.md")
    paper = _word(tmp_path, "The paper says nothing of it.")
    assert _opened(project, paper) == 0
    _claims(project, *_quotes(SUPPLEMENTARY))
    (claim,) = _said(project, capsys)["reviewers"][0]["points"][0]["claims"]
    assert claim["unsure"]["why"] == "supplement" and claim["unsure"]["nearest"] is None
    shutil.rmtree(project / "revision")
    assert _opened(project, paper, _word(tmp_path, OLD_SENTENCE, name="Appendix.docx")) == 0
    _claims(project, *_quotes(SUPPLEMENTARY, OLD_SENTENCE))
    new, old = _said(project, capsys)["reviewers"][0]["points"][0]["claims"]
    assert new["findings"] == [] and new["unsure"] is None
    assert [one["code"] for one in old["findings"]] == ["quoted-text-not-new"]
    kept = project / "revision" / "round-1" / "submitted"
    assert {one.name for one in kept.iterdir()} >= {
        "printed.md", "printed-2.md", "manuscript.docx", "supplementary.docx"}  # fmt: skip


def _tex(folder: Path, body: str) -> Path:
    path = folder / "paper.tex"
    path.write_text("\\documentclass{article}\n\\begin{document}\n" + body + "\n\\end{document}\n",
                    encoding="utf-8", newline="\n")  # fmt: skip
    return path


def test_a_round_is_opened_from_a_latex_file_and_those_it_inputs(
    project: Path, tmp_path: Path, capsys
) -> None:
    (tmp_path / "methods.tex").write_text("Each record was \\emph{read} twice\nby hand.\n",
                                          encoding="utf-8")  # fmt: skip
    paper = _tex(tmp_path, "The class is known for it \\cite{smith2019}.\n\n\\input{methods}")
    _write(project, OLD_SENTENCE, CITED, FRESH)
    assert _opened(project, paper) == 0
    _claims(project, *_quotes(FRESH, OLD_SENTENCE, CITED))
    told = _said(project, capsys)
    new, old, cited = told["reviewers"][0]["points"][0]["claims"]
    assert new["findings"] == [] and new["unsure"] is None
    assert [one["code"] for one in old["findings"]] == ["quoted-text-not-new"]
    assert cited["unsure"]["why"] == "printed" and "smith2019" in cited["unsure"]["nearest"]
    assert told["sent"]["document"] is None and told["sent"]["files"] == ["paper.tex"]


def test_a_latex_paper_without_a_file_it_inputs_opens_no_round(
    project: Path, tmp_path: Path, capsys
) -> None:
    """Every sentence of the missing file would be taken for a new one."""
    assert _opened(project, _tex(tmp_path, "One line.\n\n\\input{methods}")) == 1
    assert "methods" in capsys.readouterr().out and not (project / "revision").exists()


def test_a_sentence_a_file_read_in_part_does_not_hold_is_not_told_to_be_new(
    project: Path, tmp_path: Path, capsys
) -> None:
    body = f"{OLD_SENTENCE}\n\n\\ifdraft\nWe wrote this for ourselves.\n\\fi\n\nThe end."
    _write(project, FRESH, OLD_SENTENCE)
    assert _opened(project, _tex(tmp_path, body)) == 0
    assert "not read" in capsys.readouterr().out
    _claims(project, *_quotes(FRESH, OLD_SENTENCE))
    new, old = _said(project, capsys)["reviewers"][0]["points"][0]["claims"]
    assert new["unsure"]["why"] == "unread"
    assert [one["code"] for one in old["findings"]] == ["quoted-text-not-new"]


#: A sentence, and places of a LaTeX file where it stands: what the file prints there is read, or
#: the sentence is found in the file as it is typed, and an author is asked.
SAID = "Every scan was read twice by two of the authors."


@pytest.mark.parametrize("typed, says", [
    ("{}", OLD), ("\\section*{{{}}}", OLD), ("\\title{{{}}}", OLD), ("\\footnote{{{}}}", OLD),
    ("\\begin{{itemize}}\\item {}\\item b\\end{{itemize}}", OLD),
    ("\\begin{{figure}}\\caption[Short]{{{}}}\\end{{figure}}", OLD),
    ("\\begin{{tabular}}{{ll}}a & {}\\\\\\end{{tabular}}", OLD),
    ("\\begin{{longtable}}{{ll}}\\caption{{{}}}\\\\a & b\\\\\\end{{longtable}}", OLD),
    ("\\begin{{table}}\\begin{{tabular}}{{l}}a\\\\\\end{{tabular}}\\\\ \\small {}\\end{{table}}",
     UNSURE),
    ("\\captionof{{figure}}{{{}}}", UNSURE),
    ("\\begin{{table*}}\\begin{{tabular}}{{l}}a\\\\\\end{{tabular}} {}\\end{{table*}}", UNSURE),
    # Known gaps: what a command takes and nothing prints in the text; and a remark is no text.
    ("\\keywords{{{}}}", NEW), ("% {}", NEW),
])  # fmt: skip
def test_a_sentence_is_found_wherever_a_latex_file_has_it(
    tmp_path: Path, typed: str, says: str
) -> None:
    wrapped = SAID.replace(" ", "\n") if "%" not in typed else SAID
    text = read_sent(_tex(tmp_path, f"Before it.\n\n{typed.format(wrapped)}\n\nAfter it.")).text
    said = newness(SAID, text, source=True)
    assert said.answer == says, said
    assert says != UNSURE or said.why == "unread" and SAID in said.nearest


#: Macros of the authors' own, in the paper; `\medicine` is in a package beside it.
MACROS = r"""\usepackage{macros}
\newcommand{\drug}{metformin\xspace}
\newcommand{\ci}[2]{95\% CI #1 to #2}
\newcommand{\est}[4][95]{#2 (#1\% CI #3 to #4)}
\newcommand\msd[2]{#1 $\pm$ #2}
\def\centre{Caen}
"""


@pytest.mark.parametrize("typed, quote, other", [
    # A unit, typed in letters or named, a range, an address.
    (r"We gave \SI{5}{mg} to each.", "We gave 5 mg to each.", "We gave 6 mg to each."),
    (r"We gave \SI[per-mode=symbol]{5}{mg} and \qty{6}{mg} to each.",
     "We gave 5 mg and 6 mg to each.", "We gave 5 mg and 7 mg to each."),
    (r"We gave \SI{5}{\milli\gram} to each.", "We gave 5 mg to each.", "We gave 5 mg to none."),
    (r"It took \numrange{1}{2} hours for all.", "It took 1 to 2 hours for all.",
     "It took 1 to 3 hours for all."),
    (r"It took \SIrange{1}{2}{\hour} for all.", "It took 1 h to 2 h for all.",
     "It took 1 h to 3 h for all."),
    (r"It is at \url{https://example.org/lab-one/tool_name/releases/tag/v1.2.3/files} for all.",
     "It is at https://example.org/lab-one/tool_name/releases/tag/v1.2.3/files for all.",
     "It is at https://example.org/lab-one/other_name/releases/tag/v1.2.3/files for all."),
    (r"The doses are in \cref{tab:a,tab:b} here.", "The doses are in Tables 3 and 4 here.",
     "The doses are in the supplement here."),
    # A macro of the authors' own, with arguments and without, and in a table.
    (r"We gave \drug\ to each.", "We gave metformin to each.", "We gave metformin to none."),
    (r"\drug was given.", "Metformin was given.", "Metformin was not given."),
    (r"We gave each person \drug.", "We gave each person metformin.",
     "We gave no person metformin."),
    (r"We gave \textbf{\medicine} to each.", "We gave aspirin to each.",
     "We gave aspirin to none."),
    # Without the package beside the paper, nothing says that this one prints.
    (r"We gave \medicine\ to each.", "We gave aspirin to each.", "We gave aspirin to none."),
    # A heading of a macro and one word, which no blank line parts from the text.
    ("We did it.\n\\section{\\drug{} analysis}\nWe did this.",
     "Oral metformin analysis", "Oral metformin analysis of men"),
    (r"The odds ratio was 1.5 (\ci{1.2}{3.4}).", "The odds ratio was 1.5 (95% CI 1.2 to 3.4).",
     "The odds ratio was 1.5 (95% CI 1.2 to 3.9)."),
    (r"The ratio was \est[90]{1.5}{1.2}{1.9} in men.",
     "The ratio was 1.5 (90% CI 1.2 to 1.9) in men.",
     "The ratio was 1.6 (90% CI 1.2 to 1.9) in men."),
    (r"The age was \msd{54}{12} years.", "The age was 54 \N{PLUS-MINUS SIGN} 12 years.",
     "The age was 54 \N{PLUS-MINUS SIGN} 13 years."),
    (r"\begin{table}\caption{A.}\begin{tabular}{l}Dose of \drug{} at home\\\end{tabular}"
     r"\end{table}", "Dose of metformin at home", "Dose of metformin at work"),
    # Lines of remarks inside a sentence end no paragraph.
    ("The rate\n% one\nrose in\n  % two\nall of\n% three\nthe men \\cite{a}.",
     "The rate rose in all of the men [@b].", "The rate fell in all of the men [@b]."),
    ("The rate rose % one\nin all of the men \\cite{a}.",
     "The rate rose in all of the men [@b].", "The rate fell in all of the men [@b]."),
    # What prints nothing in its place is no word of a sentence.
    ("We wrote it.\n\\section{Methods}\n\\input{more}\n\\section{Results}\n\\input{more}",
     None, "Our methods changed."),
    (r"We saw \textcolor{red}{all} men.", None, "We saw no men."),
])  # fmt: skip
def test_what_a_command_prints_and_nothing_says_is_put_to_a_person(
    tmp_path: Path, typed: str, quote: str | None, other: str
) -> None:
    """The second round of review: a unit in letters, a range and a macro with arguments passed
    as new, and so did one that a package beside the paper defines."""
    (tmp_path / "macros.sty").write_text("\\newcommand{\\medicine}{aspirin}\n", encoding="utf-8")
    (tmp_path / "more.tex").write_text("We did this.\n", encoding="utf-8")
    file = _tex(tmp_path, typed)
    file.write_text(file.read_text(encoding="utf-8").replace("\n", f"\n{MACROS}", 1),
                    encoding="utf-8")  # fmt: skip
    text = read_sent(file).text
    assert quote is None or newness(quote, text, source=True).answer == UNSURE
    assert newness(other, text, source=True).answer == NEW


def test_what_a_command_prints_that_is_read_is_told(tmp_path: Path) -> None:
    text = read_sent(_tex(tmp_path, r"We gave \ce{H2O} to \emph{each} man.")).text
    assert newness("We gave H2O to each man.", text, source=True).answer == OLD
    assert newness("We gave milk to each man.", text, source=True).answer == NEW


def test_what_of_a_latex_file_the_comparison_does_not_tell(tmp_path: Path) -> None:
    """Known gaps: a macro with a note on it, a list of numbers in one command, a theorem's
    number and its name from one command, a cell of a macro of several words and one more, and an
    interval read as a link; and a line of remarks inside a sentence, which is then put to a
    person."""
    text = read_sent(_tex(tmp_path, "\\newcommand{\\drug}{metformin}\n\n" + "\n\n".join((
        "We gave \\drug\\footnote{Twice a day.} to each person.",
        "The doses were \\qtylist{1;2;3}{mg} for all.",
        "It follows from \\cref{thm:a} here.",
        "It was wide [1.2, 3.4](n = 30) in all.",
        "\\begin{tabular}{ll}\n\\drug{} group & 12\\\\\n\\end{tabular}",
        "The rate rose\n% as we said\nin all of the men.")))).text  # fmt: skip
    for quote in ("We gave metformin to each person.", "The doses were 1, 2 and 3 mg for all.",
                  "It follows from Theorem 3 here.", "Oral metformin group"):  # fmt: skip
        assert newness(quote, text, source=True).answer == NEW, quote
    other = "It was wide [1.2, 3.4](n = 40) in all."
    assert newness(other, text, source=True).answer == OLD
    said = newness("The rate rose in all of the men.", text, source=True)
    assert (said.answer, said.why) == (UNSURE, "within")


#: Sentences the journal had, whose source types what does not print, and a cell.
LINKED = "Details are in [the registry entry](https://example.org/a_b 'Its \"page\"'){.x}, for all."
ADDRESS = "The protocol is kept at <https://example.org/registry/view?id=12_3> for all readers."
CELL = "Treated at home with a nurse"


@pytest.mark.parametrize("form", ["docx", "tex"])
def test_what_the_journal_had_already_does_not_pass_as_new(
    project: Path, tmp_path: Path, form: str
) -> None:
    """The first round of review: each passed at submission with nothing said."""
    if shutil.which("pandoc") is None:
        pytest.skip("pandoc is not on PATH")
    words = [OLD_SENTENCE, LINKED, ADDRESS, f"| Group | Cases |\n|---|---|\n| {CELL} | none |"]
    _write(project, *words)
    (tmp_path / "s.md").write_text("\n\n".join(words), encoding="utf-8")
    file = tmp_path / f"sent.{form}"
    subprocess.run(["pandoc", str(tmp_path / "s.md"), "-s", "-o", str(file)], check=True)
    assert _opened(project, file) == 0
    for quote in (OLD_SENTENCE, LINKED, ADDRESS, CELL):
        _claims(project, *_quotes(quote))
        assert set(_found(project, submission=True)) & {
            "quoted-text-not-new", "quoted-text-unsure"}, quote  # fmt: skip


def test_a_round_opened_again_from_the_document_it_kept(project: Path, tmp_path: Path) -> None:
    """The note was lost, and the document the round kept is the only one there is."""
    _write(project, OLD_SENTENCE)
    assert _opened(project, _word(tmp_path, OLD_SENTENCE)) == 0
    _note(project).unlink()
    kept = project / "revision" / "round-1" / "submitted" / "manuscript.docx"
    before = kept.read_bytes()
    assert _opened(project, kept) == 0
    assert _note(project).is_file() and kept.read_bytes() == before


def test_a_note_with_its_record_taken_out_is_not_believed(sent: Path) -> None:
    """The kept text could then be edited, and a false claim passed with nothing said."""
    note = yaml.safe_load(_note(sent).read_text(encoding="utf-8"))
    for field in ("submitted_copy", "submitted_sha256"):
        del note[field]
    _note(sent).write_text(yaml.safe_dump(note, sort_keys=False), encoding="utf-8")
    assert "submitted-copy-altered" in _found(sent)


def test_a_file_says_nothing_of_which_source_file_changed(sent: Path, capsys) -> None:
    """The words claimed are what can be checked: that a file was revised cannot. It does not
    block, since that a sentence was taken out can be claimed in no other way."""
    _claims(sent, {"kind": "manuscript", "name": "manuscript/main.md"})
    (claim,) = _said(sent, capsys)["reviewers"][0]["points"][0]["claims"]
    ((only,),) = (claim["findings"],)
    assert only["code"] == "claimed-change-unchecked" and "As sent.docx" in only["message"]
    assert _found(sent, submission=True) == {"claimed-change-unchecked": WARN}


@pytest.mark.parametrize("files, options, says", [
    (("paper.pdf",), ("--open",), "neither a Word document nor a LaTeX source"),
    (("gone.docx",), ("--open",), "does not exist"),
    (("empty.docx",), ("--open",), "not"),
    (("As sent.docx",), (), "add --open"),
    (("As sent.docx",), ("--open", "--from", "commented.docx"), "with --from"),
    (("As sent.docx", "As sent.docx", "As sent.docx"), ("--open",), "once more its supplement"),
    (("As sent.docx", "."), ("--open",), "not both"),
])
def test_what_cannot_be_held_to_opens_no_round(
    project: Path, tmp_path: Path, capsys, files: tuple, options: tuple, says: str
) -> None:
    _word(tmp_path, OLD_SENTENCE)
    (tmp_path / "paper.pdf").write_bytes(b"%PDF-1.4\n")
    (tmp_path / "empty.docx").write_bytes(b"no archive")
    given = [x for name in files for x in ("--sent", str(tmp_path / name))]
    assert main(["respond", str(project), *options, *given]) != 0
    told = capsys.readouterr()
    assert says in told.out + told.err and not (project / "revision").exists()


def test_a_round_opened_from_a_file_is_given_no_folder(
    sent: Path, tmp_path: Path, capsys
) -> None:
    """The folder says what the source files held, and this round's claims are held to print."""
    before = _note(sent).read_bytes()
    shutil.copytree(sent, tmp_path / "before", ignore=shutil.ignore_patterns("revision"))
    capsys.readouterr()
    assert main(["respond", str(sent), "--sent", str(tmp_path / "before")]) != 0
    told = capsys.readouterr()
    assert "As sent.docx" in told.out + told.err and _note(sent).read_bytes() == before


# ------------------------------------------------------ whether a sentence is new in print

#: What an invented paper printed: a Word document's text, a line to a paragraph or a cell.
IN_PRINT = """\
Methods
The rate rose in 12% of cases (Smith et al. 2020; Jones 2019), as expected (p < 0.05). \
We enrolled 1,234 adults.(Brown 2018) See Table 1 and \u201cquoted\u201d words \u2013 a dash.
As shown by Jones (2019), it rose. The data set was kept.
Age (years)
54.2
"""


@pytest.mark.parametrize("quote, says, why", [
    # As it was, whatever the marks of emphasis, the quotation marks and the dashes.
    ('See Table 1 and "quoted" words -- a dash.', OLD, None),
    ("We `enrolled` **1234** adults.", OLD, None),
    ("Age (years)", OLD, None),
    ("54.2", OLD, None),
    # A citation is a number or a name in print, and one more or one less may be all.
    ("The rate rose in 12% of cases [@a2020; @b2019], as *expected* (p < 0.05).", UNSURE,
     "printed"),
    ("The rate rose in 12% of cases, as *expected* (p < 0.05).", UNSURE, "printed"),
    ("As shown by @b2019, it rose.", UNSURE, "printed"),
    # The number of a table moves when one is added before it.
    ('See Table 2 and "quoted" words -- a dash.', UNSURE, "printed"),
    # A sign or a space is read otherwise from one format to another.
    ("The dataset was kept.", UNSURE, "signs"),
    # Each sentence was there, one after the other in no place.
    ("We enrolled 1,234 adults. The data set was kept.", UNSURE, "apart"),
    # A formula is no part of a Word document's text.
    ("As shown by @b2019, $\\beta$ it rose.", UNSURE, "printed"),
    # A word or a number that is not there makes another sentence, whatever stands beside it.
    ("The rate rose in 13% of cases [@a2020; @b2019], as *expected* (p < 0.05).", NEW, None),
    ("The rate fell in 12% of cases [@a2020; @b2019], as *expected* (p < 0.05).", NEW, None),
    ("As shown by @b2019, it fell.", NEW, None),
    ('See Figure 1 and "quoted" words -- a dash.', NEW, None),
    ("As shown by @b2019, it rose. We enrolled many adults.", NEW, None),
    ("Nobody wrote this.", NEW, None),
    # The words of a heading that was there, and of one that stood in a sentence.
    ("Methods", OLD, None),
    ("methods", UNSURE, "signs"),
    ("The data set", UNSURE, "within"),
    ("Data set", UNSURE, "within"),
    # A sentence cut short of what was sent, at its end or its start.
    ("We enrolled 1,234 adults.", OLD, None),
    ("The rate rose in 12% of cases.", UNSURE, "within"),
    ("It rose.", UNSURE, "within"),
])  # fmt: skip
def test_a_quote_is_new_against_what_was_printed(quote: str, says: str, why: str | None) -> None:
    said = newness(quote, IN_PRINT)
    assert (said.answer, said.why) == (says, why), said


@pytest.mark.parametrize("quote, sent, says", [
    # What a source types and does not print.
    ("It is at [GitHub](https://example.org/a_(b) \"It's ours\"){target=\"_blank\"} now.",
     "It is at GitHub now.", OLD),
    ("It is at [GitHub](my file.pdf) now.", "It is at GitHub now.", OLD),
    ("It is at [GitHub][gh] now.", "It is at GitHub now.", UNSURE),
    ("It is at <https://example.org/a_b>.", "It is at https://example.org/a_b.", OLD),
    ("It is at <https://example.org/new>.", "It is at https://example.org/old.", NEW),
    ("It is at [GitHub](https://example.org).", "It is given on request.", NEW),
    ("We gave 5&nbsp;mg &amp; more, &lt; 6 in all.", "We gave 5 mg & more, < 6 in all.", OLD),
    ("AT&T gave 5&nbsp;mg.", "AT&T gave 6 mg.", NEW),
    ("The rate rose^[See [@a2020].] in men.", "The rate rose in men.", UNSURE),
    ("As @a2020 [p. 12] and @b2019 said, it rose.", "As1 and2 said, it rose.", UNSURE),
    # A number that counts what the paper holds moves with it, and the words beside it do not.
    ("They are in Additional file 3.", "They are in Additional file 2.", UNSURE),
    ("They are in S3 Table.", "They are in S2 Table.", UNSURE),
    ("They are in S3 Table for women.", "They are in S2 Table for men.", NEW),
    ("They are in Additional file 3.", "They are given on request.", NEW),
    # What stands before a sentence may be the citation the last one ends with.
    ("The dose was kept.", "The rate rose in men.4 The dose was kept.", OLD),
    ("The dose was kept.", "It rose (p < 0.05).4,5 The dose was kept.", OLD),
    ("The dose was kept.", "It rose.\N{SUPERSCRIPT FOUR} The dose was kept.", OLD),
    ("The dose was kept.", "It rose in men \N{SUPERSCRIPT TWO}. The dose was kept.", OLD),
    ("The dose was kept.", "It rose in men. [4] The dose was kept.", OLD),
    ("The dose was kept.", "It rose in men. (Smith et al. 2019) The dose was kept.", OLD),
    ("The rate rose in men.", "The rate rose in men.4 The dose was kept.", OLD),
    ("40 adults were seen.", "The rate rose in men.4 40 adults were seen.", OLD),
    ("40 adults were seen.", "The rate rose in men. [4] 40 adults were seen.", OLD),
    ("40 adults were seen.", "The rate rose in men. [4,5] (6) 40 adults were seen.", OLD),
    ("We included adults.", "1) We included adults.", OLD),
    # A number that no bracket sets apart is the sentence's own.
    ("HIV patients were enrolled.", "40 HIV patients were enrolled.", UNSURE),
    ("HIV patients were enrolled.", "It rose in men. 40 HIV patients were enrolled.", UNSURE),
    ("The dose was kept.", "(a) The dose was kept.", OLD),
    # One cut at its start stood in a longer one, whatever its first word begins with.
    ("The dose was kept.", "The rate rose, and the dose was kept.", UNSURE),
    ("HIV was tested twice.", "In all centres, HIV was tested twice.", UNSURE),
    ("40 adults were seen.", "In 2019, 40 adults were seen.", UNSURE),
    ("Lee was seen twice.", "We said that Dr. Lee was seen twice.", UNSURE),
    ("HIV was tested twice.", "As in Fig. 3 HIV was tested twice.", UNSURE),
    ("HIV was tested twice.", "As shown by Smith et al. (2019) HIV was tested twice.", UNSURE),
    ("HIV was tested twice.", "As shown by Smith et al. [4] HIV was tested twice.", UNSURE),
    ("HIV was tested twice.", "It rose (in men) HIV was tested twice.", UNSURE),
    # The point of a number with no zero before it is no stop, and what is left no cell's.
    ("P < .05", "P\nThe rate rose (P < .05) in men.", UNSURE),
    ("*P < .05", "P\nThe rate rose (P < .05) in men.", UNSURE),
    ("\N{GREEK SMALL LETTER BETA} = .32", "\N{GREEK SMALL LETTER BETA}\nThe slope "
     "(\N{GREEK SMALL LETTER BETA} = .32) was steep.", UNSURE),
    ("Age \N{GREATER-THAN OR EQUAL TO} .5",
     "Age\nThe scale has Age \N{GREATER-THAN OR EQUAL TO} .5 in it.", UNSURE),
    ("P < .05", "P\nP < .05\nIt rose.", OLD),
    ("P < .01", "P\nThe rate rose (P < .05) in men.", NEW),
    # After what closes a word it is one, and the number a citation's.
    ("It rose by 5%.", "It rose by 5%.4 The dose was kept.", OLD),
    ("It rose (in men).", "It rose (in men).4 The dose was kept.", OLD),
    ("It rose in m^2^.4", "It rose in m^2^.4 The dose was kept.", UNSURE),
    # Two sentences are two where the stop is inside a bracket or a quotation.
    ("The rate rose (p < 0.05).", "The rate rose (p < 0.05), as expected.", UNSURE),
    ('They said "yes."', "They said \N{LEFT DOUBLE QUOTATION MARK}yes."
     "\N{RIGHT DOUBLE QUOTATION MARK}", OLD),
    # A character that stands for a citation here, typed by somebody.
    ("The &#1048576; rate rose.", f"The {chr(0x100000)} rate rose.", OLD),
])  # fmt: skip
def test_a_quote_is_new_whatever_its_source_types(quote: str, sent: str, says: str) -> None:
    said = newness(quote, sent)
    assert said.answer == says, said


@pytest.mark.parametrize("quote, sent, says", [
    ("They are in Tables 3 and 4.", f"They are in {POINTER}.", UNSURE),
    ("They are in Fig. 3 for women.", f"They are in {POINTER} for men.", NEW),
    ("They are in Table 3 and the supplement.", f"They are in {POINTER}.", NEW),
    # Only what the file prints says that a sentence is an old one, and either that it is new.
    ("Notes stand here.", f"Text.{TYPED}a b Notes stand here.", UNSURE),
    ("Notes stand there.", f"Text.{TYPED}a b Notes stand here.", NEW),
    ("We gave metformin weekly.", f"We gave daily.{TYPED}We gave \\drug daily.", NEW),
    # A citation after the stop is the sentence's, on both sides, whatever comes after it.
    ("The rate rose in men.[@a]", "The rate rose in men.[@a]", OLD),
    ("The rate rose in men.[@a]", "The rate rose in men.[@a] It fell in women.", OLD),
    ("The rate rose in men. [@a]", "It fell. The rate rose in men. [@a] It fell in women.", OLD),
    ("The rate rose in men.^4^", "The rate rose in men.^4^ It fell in women.", OLD),
    ("The rate rose in men.", "The rate rose in men.[@a] It fell in women.", OLD),
    ("It fell in women.", "The rate rose in men.[@a] It fell in women.", OLD),
    ("40 women were seen.", "The rate rose in men.[@a] 40 women were seen.", OLD),
    ("The rate rose in men.[@b]", "The rate rose in men.[@a] It fell in women.", UNSURE),
    ("The rate rose in dogs.[@a]", "The rate rose in men.[@a] It fell in women.", NEW),
    ("HIV was tested twice.[@a]", "In all, HIV was tested twice.[@a] It fell.", UNSURE),
    ("HIV patients were seen.", "The rate rose. $n = 40$ HIV patients were seen.", UNSURE),
])  # fmt: skip
def test_a_quote_is_new_against_a_latex_file(quote: str, sent: str, says: str) -> None:
    said = newness(quote, sent, source=True)
    assert said.answer == says, said


def test_what_the_comparison_does_not_tell() -> None:
    """Known gaps: a number that counts what no name here does; and, put to a person, a number
    with no citation near it that was taken out, one after a word that also counts displays, and
    a sentence after one that ends on a letter alone, on a month, a unit or a company's form cut
    short, or on a number with a citation's."""
    assert newness("See Supplementary Data 3.", "See Supplementary Data 2.").answer == NEW
    for quote, sent in (
        ("We enrolled adults.", "We enrolled 40 adults."),
        ("We showed the videos to 40 patients.", "We showed the videos to 30 patients."),
        ("The dose was kept.", "It rose in group A. The dose was kept."),
        ("The dose was kept.", "It rose in Dec. The dose was kept."),
        ("The dose was kept.", "It lasted 30 min. The dose was kept."),
        ("The dose was kept.", "It was made by Pfizer Inc. The dose was kept."),
        ("The dose was kept.", "It was made by Merck & Co. The dose was kept."),
        ("The dose was kept.", "It rose in 2019.4 The dose was kept."),
    ):
        assert newness(quote, sent).answer == UNSURE, quote


def test_the_file_is_read_once_for_all_the_claims_of_a_round(
    sent: Path, capsys, monkeypatch
) -> None:
    """The second round of review: each claim read the file again, 15 seconds for 20 claims of
    a long paper, each time the app opened its page."""
    from manuscript_guard.gates import as_sent

    read, real = [], as_sent._Sent
    monkeypatch.setattr(as_sent, "_Sent", lambda *given: read.append(1) or real(*given))
    _claims(sent, *_quotes(FRESH, OLD_SENTENCE, CITED))
    _said(sent, capsys)
    assert len(read) == 1


def test_a_character_typed_by_a_very_long_number_stops_nothing() -> None:
    """Python refuses to read a number of more than 4,300 digits."""
    typed = f"The rate rose&#{'0' * 5000}32;in men."
    assert newness(typed, "The rate rose in men.").answer == OLD
    assert newness(typed, "The rate rose in women.").answer == NEW


def test_a_clause_with_a_year_taken_out_is_put_to_a_person() -> None:
    """Known gaps: a citation by name prints words and a year, and so does such a clause."""
    sent = "The rate, which was high in 2020, rose in all of the sites."
    said = newness("The rate rose in all of the sites.", sent)
    assert (said.answer, said.why) == (UNSURE, "printed")


def test_a_doubt_shows_the_words_that_come_nearest() -> None:
    assert newness("As shown by @b2019, it rose.", IN_PRINT).nearest == (
        "As shown by Jones (2019), it rose.")  # fmt: skip
