"""`review --json`: the comments co-authors left in Word, beside the panel's rounds, for a program
that shows them and lets their authors answer (`comments_told.py`). What G11 says of them is
`test_filed_comments.py`'s; here is that each comment is there with its words, where its
paragraph is now, and what `review --answer` takes to answer it."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
import yaml

from manuscript_guard.cli import main
from manuscript_guard.contracts import load_project
from manuscript_guard.filed_comments import Reply, Thread, _digest, plan_filing, write_filing
from manuscript_guard.gates import check_review
from manuscript_guard.roundtrip import tagged_paragraphs

METHODS, AIM = "mg-p-maincbb16c-12", "mg-p-maincbb16c-8"
ANN = "review/comments/manuscript-aaaaaaaaaaaa/ann-coauthor.yaml"
SUPPLEMENT = "review/comments/supplementary-aaaaaaaaaaaa/bo-sample.yaml"


def _file(root: Path, *threads: Thread, supplementary: bool = False) -> None:
    project = load_project(root)[0]
    for filing in plan_filing(project, threads, stamp="a" * 64, printed=None,
                              supplementary=supplementary, today="2026-10-20"):  # fmt: skip
        write_filing(filing)


@pytest.fixture
def commented(project: Path) -> Path:
    """The example with four comments of one co-author on its text and one of another on its
    supplement, as `import` and `checker import` file them."""
    source = {name: found[1] for name, found in tagged_paragraphs(load_project(project)[0]).items()}
    ann = {"author": "Ann Coauthor", "date": "2026-10-19"}
    _file(
        project,
        Thread(key="durable:01", text="Why this database?", block="paragraph",
               anchored="a synthetic spontaneous reporting", where=METHODS,
               paragraph_sha256=_digest(source[METHODS]), resolved=True,
               replies=(Reply("Bo Sample", "2026-10-20", "It was at hand."),), **ann),
        Thread(key="durable:02", text="Too long.", block="paragraph",
               anchored="This analysis asks whether", where=AIM,
               paragraph_sha256=_digest(source[AIM]), **ann),
        Thread(key="page:03", text="Which year?", block="table", anchored="", **ann),
        Thread(key="text:04", text="", block="text", anchored="nowhere in it", author=ann["author"],
               date=""),
    )  # fmt: skip
    _file(project, Thread(key="durable:05", author="Bo Sample", date="2026-10-19",
                          text="A code is missing.", block="paragraph",
                          anchored="Events were coded with"), supplementary=True)  # fmt: skip
    main_text = project / "manuscript" / "main.md"
    text = main_text.read_text(encoding="utf-8")
    assert text.count("This analysis asks whether") == 1
    main_text.write_text(text.replace("This analysis asks whether", "This analysis asks if"),
                         encoding="utf-8", newline="\n")  # fmt: skip
    return project


def said(root: Path, capsys, *options: str) -> dict:
    """What `review --json` prints: all of it, which `held_json.py` holds to the schema."""
    capsys.readouterr()
    main(["review", str(root), "--json", *options])
    return json.loads(capsys.readouterr().out)


def line_of(root: Path, words: str, file: str = "main.md") -> int:
    text = (root / "manuscript" / file).read_text(encoding="utf-8")
    return text[: text.index(words)].count("\n") + 1


def test_each_comment_is_there_with_its_words_and_where_it_is_now(commented: Path, capsys) -> None:
    ann, bo = said(commented, capsys)["comments"]
    assert {key: ann[key] for key in ("file", "commenter", "document", "filed_on", "counts")} == {
        "file": ANN, "commenter": "Ann Coauthor", "document": "manuscript",
        "filed_on": "2026-10-20", "counts": {"raised": 4, "open": 4}}  # fmt: skip
    assert (bo["file"], bo["commenter"], bo["document"]) == (SUPPLEMENT, "Bo Sample",
                                                             "supplementary")  # fmt: skip
    one, two, three, four = ann["raised"]
    assert {key: value for key, value in one.items() if key != "findings"} == {
        "id": "c1", "severity": "comment", "finding": "Why this database?", "date": "2026-10-19",
        "block": "paragraph", "anchored": "a synthetic spontaneous reporting",
        "at": {"file": "manuscript/main.md",
               "line": line_of(commented, "We analysed a synthetic spontaneous")},
        "paragraph": "as-filed", "on_the_page": False, "resolved_in_word": True,
        "replies": [{"by": "Bo Sample", "date": "2026-10-20", "text": "It was at hand."}],
        "answered": False, "answer": None}  # fmt: skip
    # Its paragraph was changed, and the words it was made on are gone with that: no place.
    assert (two["paragraph"], two["at"]) == ("changed", None)
    assert (three["on_the_page"], three["paragraph"], three["block"]) == (True, "not-known",
                                                                          "table")  # fmt: skip
    assert (four["finding"], four["date"], four["at"]) == ("", None, None)
    assert bo["raised"][0]["at"] == {
        "file": "manuscript/supplementary/S1_code_lists.md",
        "line": line_of(commented, "Events were coded with", "supplementary/S1_code_lists.md")}


@pytest.mark.parametrize("options", [[], ["--submission"]])
def test_what_the_check_says_of_a_comment_is_beside_it_and_nowhere_else(
    commented: Path, capsys, options: list[str]
) -> None:
    record = commented / ANN
    held = yaml.safe_load(record.read_text(encoding="utf-8"))
    held["findings"][1]["finding"] = "Reworded by hand."
    held["findings"][2]["resolution"] = "It says 2019."
    record.write_text(yaml.safe_dump(held, sort_keys=False), encoding="utf-8", newline="\n")
    (record.parent / "torn.yaml").write_text("findings: [", encoding="utf-8")
    told = said(commented, capsys, *options)
    ann, bo = told["comments"]
    assert [[found["code"] for found in one["findings"]] for one in ann["raised"]] == [
        ["comment-unanswered"], ["comment-unanswered"], [], ["comment-unanswered"]]  # fmt: skip
    assert "Reworded by hand." in ann["raised"][1]["findings"][0]["message"]
    assert [one["code"] for one in ann["findings"]] == ["comments-altered"]
    assert ann["counts"] == {"raised": 4, "open": 3} and not bo["findings"]
    # A record nobody can read has no comments to show, and is said to be there.
    assert "comments-unreadable" in [one["code"] for one in told["findings"]]
    report = check_review(load_project(commented)[0], submission=bool(options))
    of_comments = [one for one in report.findings if one.code.startswith("comment")]
    given = [*told["findings"], *(one for by in told["comments"] for one in by["findings"]),
             *(one for by in told["comments"] for each in by["raised"] for one in each["findings"])]
    assert sorted((one["code"], one["severity"], one["message"]) for one in given
                  if one["code"].startswith("comment")) == sorted(
        (one.code, one.severity, str(one.message)) for one in of_comments)  # fmt: skip


def test_a_comment_is_answered_with_what_is_said_of_it(commented: Path, capsys) -> None:
    """Its record's `file` and `digest` and its `id` are what `review --answer` takes."""
    for _ in range(2):
        ann = said(commented, capsys)["comments"][0]
        assert ann["digest"] == hashlib.sha256((commented / ann["file"]).read_bytes()).hexdigest()
        one = next(each for each in ann["raised"] if not each["answered"])
        assert main(["review", str(commented), "--answer", one["id"], "--in", ann["file"],
                     "--record-digest", ann["digest"], "--leave", "It is the only one.",
                     "--as", "Example"]) == 0  # fmt: skip
    ann = said(commented, capsys)["comments"][0]
    assert [one["answered"] for one in ann["raised"]] == [True, True, False, False]
    assert ann["raised"][0]["answer"]["overridden_by"] == "Ada Example"
    assert ann["counts"] == {"raised": 4, "open": 2} and not ann["raised"][0]["findings"]


def _on_the_methods(root: Path) -> str:
    """The example's Methods, with a comment filed on them."""
    source = tagged_paragraphs(load_project(root)[0])[METHODS][1]
    _file(root, Thread(key="durable:01", author="Ann Coauthor", date="2026-10-19", text="Why?",
                       block="paragraph", anchored="a synthetic spontaneous reporting",
                       where=METHODS, paragraph_sha256=_digest(source)))  # fmt: skip
    return source


def _typed(root: Path, file: str, change) -> None:
    path = root / "manuscript" / file
    path.write_text(change(path.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")


def test_a_paragraph_the_supplement_repeats_is_changed_once_the_paper_s_is(
    project: Path, capsys
) -> None:
    """The supplement's copy still had the words that were commented on (review of #1355)."""
    source = _on_the_methods(project)
    _typed(project, "supplementary/S1_code_lists.md", lambda text: f"{text}\n\n{source}\n")
    (one,) = said(project, capsys)["comments"][0]["raised"]
    assert one["paragraph"] == "as-filed"
    _typed(project, "main.md", lambda text: text.replace(source, f"In short. {source}"))
    (one,) = said(project, capsys)["comments"][0]["raised"]
    # Its words stand more than once in the paper, so no line is guessed.
    assert (one["paragraph"], one["at"]) == ("changed", None)


@pytest.mark.parametrize("its_own_words", [False, True], ids=["beside them", "the words"])
def test_a_paragraph_the_paper_has_twice_is_not_placed_on_its_copy_once_reworded(
    project: Path, capsys, its_own_words: bool
) -> None:
    """The copy's line was named (review of #1355). Nothing tells a paragraph reworded beside its
    copy from one that moved there. That the paragraph is as it was filed is still said of it, a
    known gap."""
    source = _on_the_methods(project)
    now = source.replace("a synthetic spontaneous reporting", "an invented reporting")
    assert now != source
    now = now if its_own_words else f"In short. {source}"
    _typed(project, "main.md", lambda text: text.replace(source, now)
           + f"\n\n# Again\n\n{source}\n")  # fmt: skip
    (one,) = said(project, capsys)["comments"][0]["raised"]
    assert (one["paragraph"], one["at"]) == ("as-filed", None)


def test_a_paragraph_written_anew_where_it_was_commented_on_is_taken_for_its_copy(
    project: Path, capsys
) -> None:
    """A known gap: most of its words gone, it reads as one that moved to where its copy is."""
    source = _on_the_methods(project)
    _typed(project, "main.md", lambda text: text.replace(source, "We made every report up.")
           + f"\n\n# Again\n\n{source}\n")  # fmt: skip
    (one,) = said(project, capsys)["comments"][0]["raised"]
    assert one["at"]["line"] == line_of(project, "# Again") + 2


@pytest.mark.parametrize("above", ["", "One.\n\nTwo.\n\n"], ids=["as filed", "moved"])
def test_of_two_paragraphs_that_read_the_same_neither_is_named(
    project: Path, capsys, above: str
) -> None:
    """A comment on the second of two, each three paragraphs on since: the identifier, which is a
    position, then named the first."""
    first = tagged_paragraphs(load_project(project)[0])[METHODS][1]
    _typed(project, "main.md",
           lambda text: text.replace(first, f"{first}\n\nBetween them.\n\n{first}"))  # fmt: skip
    held = tagged_paragraphs(load_project(project)[0])
    second = [name for name, found in held.items() if found[1] == first][1]
    _file(project, Thread(key="durable:01", author="Ann Coauthor", date="2026-10-19", text="Why?",
                          block="paragraph", anchored="a synthetic spontaneous reporting",
                          where=second, paragraph_sha256=_digest(first)))  # fmt: skip
    _typed(project, "main.md", lambda text: text.replace(first, above + first, 1))
    (one,) = said(project, capsys)["comments"][0]["raised"]
    assert (one["paragraph"], one["at"]) == ("as-filed", None)
    (finding,) = one["findings"]
    assert 'on a paragraph, at the words "a synthetic spontaneous reporting"' in finding["message"]


def test_of_two_paragraphs_with_marks_in_the_words_a_third_is_not_named(
    project: Path, capsys
) -> None:
    """Theirs are `the *patients*`, so the words as Word shows them are found in the third alone."""
    source = "We followed the *patients* for a year."
    _typed(project, "main.md", lambda text: f"{text}\n\n{source}\n\nAgain.\n\n{source}\n\n"
           "All the patients were counted.\n")  # fmt: skip
    held = tagged_paragraphs(load_project(project)[0])
    where = next(name for name, found in held.items() if found[1] == source)
    _file(project, Thread(key="durable:01", author="Ann Coauthor", date="2026-10-19", text="Why?",
                          block="paragraph", anchored="the patients", where=where,
                          paragraph_sha256=_digest(source)))  # fmt: skip
    (one,) = said(project, capsys)["comments"][0]["raised"]
    assert one["at"] is None


@pytest.mark.parametrize("marked", [False, True], ids=["plain", "marked up"])
def test_a_neighbour_that_has_the_words_too_is_not_taken_for_the_paragraph(
    project: Path, capsys, marked: bool
) -> None:
    """One paragraph written above, and the identifier names the one before. It is no copy."""
    before = "We counted the patients."
    words = "*patients*" if marked else "patients"
    source = f"We followed the {words} for a year."
    _typed(project, "main.md", lambda text: f"{text}\n\n{before}\n\n{source}\n")
    held = tagged_paragraphs(load_project(project)[0])
    (where,) = [name for name, found in held.items() if found[1] == source]
    _file(project, Thread(key="durable:01", author="Ann Coauthor", date="2026-10-19", text="Why?",
                          block="paragraph", anchored="the patients", where=where,
                          paragraph_sha256=_digest(source)))  # fmt: skip
    _typed(project, "main.md", lambda text: text.replace(before, f"One more.\n\n{before}"))
    assert tagged_paragraphs(load_project(project)[0])[where][1] == before
    (one,) = said(project, capsys)["comments"][0]["raised"]
    assert one["at"]["line"] == line_of(project, source)


def test_a_comment_on_a_table_typed_in_the_text_has_its_row(project: Path, capsys) -> None:
    """`init --from` brings the tables of a Word paper in so."""
    row = "| Recruitment setting | Hospital |"
    _typed(project, "main.md", lambda text: f"{text}\n\n| Item | Value |\n|---|---|\n{row}\n")
    _file(project, Thread(key="durable:01", author="Ann Coauthor", date="2026-10-19", text="Which?",
                          block="table", anchored="Recruitment setting"))  # fmt: skip
    (one,) = said(project, capsys)["comments"][0]["raised"]
    assert one["at"] == {"file": "manuscript/main.md", "line": line_of(project, row)}


def test_the_words_of_a_table_are_not_looked_for_in_the_prose(project: Path, capsys) -> None:
    """A table is put in by its name, so the one place the text has a cell's words is another
    (review of #1355)."""
    words = "Results were consistent"
    _typed(project, "main.md", lambda text: f"{text}\n\n{words} across sites.\n")
    _file(project, *(Thread(key=f"durable:0{number}", author="Ann Coauthor", date="2026-10-19",
                            text="Which?", block=block, anchored=words)
                     for number, block in enumerate(("table", "list item"))))  # fmt: skip
    table, item = said(project, capsys)["comments"][0]["raised"]
    assert table["at"] is None and item["at"]["line"] == line_of(project, words)
    assert f'on a table, at the words "{words}"' in table["findings"][0]["message"]


def test_the_words_of_a_caption_are_placed_where_the_prose_has_them(project: Path, capsys) -> None:
    """A known gap: inside another word too, "bstract" in "Abstract"."""
    _file(project, Thread(key="durable:01", author="Ann Coauthor", date="2026-10-19",
                          text="Which?", block="caption", anchored="bstract"))  # fmt: skip
    (one,) = said(project, capsys)["comments"][0]["raised"]
    assert one["at"] == {"file": "manuscript/main.md", "line": line_of(project, "bstract")}


def test_a_manuscript_that_cannot_be_read_hides_no_comment(commented: Path, capsys) -> None:
    (commented / "manuscript" / "notes.md").write_bytes("Caf\u00e9".encode("cp1252"))
    ann, _bo = said(commented, capsys)["comments"]
    assert [one["paragraph"] for one in ann["raised"]] == ["not-known"] * 4
    assert [one["finding"] for one in ann["raised"]] == [
        "Why this database?", "Too long.", "Which year?", ""]  # fmt: skip


def test_a_paper_with_no_panel_and_no_comment_has_an_empty_list(project: Path, capsys) -> None:
    assert said(project, capsys)["comments"] == []
