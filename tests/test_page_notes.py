"""A co-author's notes on the paper, written in the reading view of their checker page (PR 4 of
the view; DESIGN.md, "A co-author reads the paper where its checks are").

A note goes back in the answers file, with what the page was built from and the record of its
paragraphs, and `checker import` files it under `review/comments/` as `import` files a comment
left in Word: in the same record as that person's Word comments on the same build, known again
by the page's id for it, on the paragraph it was made on where the paragraph reads as it did
(Basile, 2026-12-18: "Margin button, selection anchors", "Any block shown", "With their Word
comments", "Their own notes only"). G11 then holds it until the author answers it.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from test_checking import _page, _rows, _send

from manuscript_guard.checking.reading import render
from manuscript_guard.cli import main
from manuscript_guard.contracts import load_project
from manuscript_guard.filed_comments import Thread, plan_filing, record_path, write_filing
from manuscript_guard.roundtrip import paragraph_record, tagged_paragraphs

pytestmark = pytest.mark.paper_view

NOTE_ID = "a1b2c3d4e5f60718"
SAID = "Is this before or after the exclusions?"


@pytest.fixture(autouse=True)
def outside_ci(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CI", raising=False)


def built(project: Path) -> dict:
    """The page built for Ada Example, as it carries its data."""
    assert main(["checker", "build", str(project), "--for", "Ada Example"]) == 0
    return _page(project / "checks" / "check-ada-example.html")


def first_paragraph(project: Path, supplementary: bool = False) -> tuple[str, str]:
    """The identifier and source text of the first tagged paragraph of the paper or of its
    supplement."""
    folder = "supplementary/" if supplementary else "main.md"
    paragraphs = tagged_paragraphs(load_project(project)[0]).items()
    return next((name, text) for name, (path, text, _start) in paragraphs
                if path.relative_to(project / "manuscript").as_posix().startswith(folder))


def saved(page: dict, notes: list[dict], **changed) -> dict:
    """The answers file the page writes with `notes` and no answer, as `answersFile()` does."""
    document = {
        "schema": "manuscript-guard/checking-answers/3",
        "bundle": page["bundle"], "by": page["by"], "built_on": page["built_on"],
        "orcid": page["person"]["orcid"], "token": page["token"], "state": page["state"],
        "saved_on": "2026-12-18T10:05:00+09:00", "answers": [],
        "built_from": page["paper"]["notes"]["built_from"],
        "paragraphs": page["paper"]["notes"]["paragraphs"],
        "notes": [{**one, "built_from": one["built_from"] or page["paper"]["notes"]["built_from"]}
                  for one in notes],
    }  # fmt: skip
    document.update(changed)
    return document


def note(where: str, anchored: str, *, block: str = "paragraph", document: str = "manuscript",
         ident: str = NOTE_ID, text: str = SAID, built_from: str = "") -> dict:  # fmt: skip
    """A note as the page writes it; made on the page `saved` writes the file of, unless
    `built_from` names another build."""
    return {"id": ident, "document": document, "block": block, "where": where,
            "anchored": anchored, "text": text, "at": "2026-12-18T10:00:00+09:00",
            "built_from": built_from}  # fmt: skip


def imported(project: Path, document: dict, capsys: pytest.CaptureFixture[str]) -> str:
    capsys.readouterr()
    assert main(["checker", "import", str(project), "--answers",
                 str(_send(project, "answers-ada.json", document))]) == 0  # fmt: skip
    return capsys.readouterr().out


def record_of(project: Path, page: dict, supplementary: bool = False) -> dict:
    path = record_path(load_project(project)[0], page["paper"]["notes"]["built_from"],
                       supplementary, "Ada Example")  # fmt: skip
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_each_paragraph_of_the_view_carries_its_identifier_and_the_page_its_record(
    project: Path,
) -> None:
    """The paragraph a note is made on is known by the identifier the build gives it, which
    the Word copy carries too, and the page carries what each paragraph read at its build, as
    a Word copy records it, for `checker import` to vouch for the identifier with."""
    from manuscript_guard.gates.review import document_digest

    loaded = load_project(project)[0]
    paper = render(loaded)
    named = re.findall(r'data-para="([^"]+)"', paper.html)
    assert sorted(named) == sorted(tagged_paragraphs(loaded)), named
    for name, (_path, text, _start) in tagged_paragraphs(loaded).items():
        # The identifier stands at its own paragraph's start.
        at = paper.html.index(f'data-para="{name}"')
        assert paper.html.rfind("<p", 0, at) > paper.html.rfind("</p>", 0, at), name
        assert text.split()[0].strip("*_[") in paper.html[at:at + 400 + len(text)], name
    assert paper.payload({})["notes"] == {"built_from": document_digest(loaded),
                                          "paragraphs": paragraph_record(loaded)}


def test_a_span_written_with_a_paragraph_s_name_takes_it_from_both(project: Path) -> None:
    """An author's span carrying the class and the name the view gives a paragraph is no mark
    of the view's: neither copy is kept, and a note there is filed on its words."""
    loaded = load_project(project)[0]
    name, _text = first_paragraph(project)
    main_md = project / "manuscript" / "main.md"
    main_md.write_text(main_md.read_text(encoding="utf-8").replace(
        "# Data availability", f'[]{{.mg-para data-para="{name}"}}Copied.\n\n# Data availability'),
        encoding="utf-8")  # fmt: skip
    assert f'data-para="{name}"' not in render(loaded).html


def test_a_note_on_a_paragraph_is_filed_with_their_word_comments_until_answered(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from manuscript_guard.gates import check_review

    page = built(project)
    name, text = first_paragraph(project)
    loaded = load_project(project)[0]
    stamp = page["paper"]["notes"]["built_from"]
    # A Word comment of theirs on the same build, filed first: the note joins its record.
    word = Thread(key="durable:1A2B3C4D", author="Ada Example", date="2026-12-17",
                  text="A comment from Word.", block="heading", anchored="Methods")
    write_filing(plan_filing(loaded, [word], stamp=stamp, printed=None, supplementary=False,
                             today="2026-12-17")[0])  # fmt: skip
    said = imported(project, saved(page, [note(name, text[:40])]), capsys)
    assert "1 note(s) from the page filed in review/comments/manuscript-" in said, said
    record = record_of(project, page)
    assert [f["key"] for f in record["findings"]] == ["durable:1A2B3C4D", f"page:{NOTE_ID}"]
    filed = record["findings"][1]
    assert filed == {"id": "c2", "key": f"page:{NOTE_ID}", "severity": "comment",
                     "date": "2026-12-18", "block": "paragraph", "where": name,
                     "paragraph_sha256": digest(text), "anchored": text[:40],
                     "finding": SAID}  # fmt: skip
    assert _rows(project) == []
    report = check_review(load_project(project)[0], submission=True)
    found = [f for f in report.failures if f.code == "comment-unanswered"]
    assert len(found) == 2 and "comments-altered" not in {f.code for f in report.failures}
    (from_page,) = [f for f in found if SAID in f.message]
    assert "made on the checker page" in from_page.message, from_page.message
    assert "in manuscript/main.md, line " in from_page.message, from_page.message
    # Saved again with the note reworded: known again by its id, and the record keeps the
    # words first filed, as it keeps a Word comment's.
    said = imported(project, saved(page, [note(name, text[:40], text="Reworded.")]), capsys)
    assert "filed already" in said and "reads differently" in said, said
    assert record_of(project, page)["findings"][1]["finding"] == SAID


def test_a_note_on_a_paragraph_changed_since_the_page_is_filed_unmatched(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The paragraph's identifier is vouched for as a Word copy's is: where the paragraph no
    longer reads as it did when the page was built, the note keeps its words and no place."""
    page = built(project)
    name, text = first_paragraph(project)
    main_md = project / "manuscript" / "main.md"
    main_md.write_text(main_md.read_text(encoding="utf-8").replace(text, text + " Added since."),
                       encoding="utf-8")  # fmt: skip
    imported(project, saved(page, [note(name, text[:40])]), capsys)
    (filed,) = record_of(project, page)["findings"]
    assert filed["unmatched"] is True and "where" not in filed and "paragraph_sha256" not in filed


def test_a_paragraph_whose_identifier_moved_since_the_page_is_followed(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A paragraph added above it since moves its identifier; the note follows the paragraph,
    as an edit in a Word copy does, where what stood around it stands as it did: not beside
    the paragraph added (`roundtrip._followed`)."""
    page = built(project)
    tagged = [(n, t) for n, (path, t, _s) in tagged_paragraphs(load_project(project)[0]).items()
              if path.name == "main.md"]  # fmt: skip
    (_first, above), (name, text) = tagged[0], tagged[2]
    main_md = project / "manuscript" / "main.md"
    main_md.write_text(main_md.read_text(encoding="utf-8").replace(
        above, f"A paragraph added above it.\n\n{above}", 1), encoding="utf-8")  # fmt: skip
    imported(project, saved(page, [note(name, text[:40])]), capsys)
    (filed,) = record_of(project, page)["findings"]
    now = {t: n for n, (_p, t, _s) in tagged_paragraphs(load_project(project)[0]).items()}
    assert filed["where"] == now[text] != name and filed["paragraph_sha256"] == digest(text)


def test_a_note_a_later_page_places_again_is_not_filed_twice(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A page rebuilt after another paragraph changed places the note again, as of its own
    build, and sends it. It was filed already under the first build: it is known by its
    identifier there, and filed nowhere else (round 1 of #1176)."""
    first = built(project)
    tagged = [(n, t) for n, (path, t, _s) in tagged_paragraphs(load_project(project)[0]).items()
              if path.name == "main.md"]  # fmt: skip
    (_changed, words), (name, text) = tagged[0], tagged[2]
    imported(project, saved(first, [note(name, text[:40])]), capsys)
    main_md = project / "manuscript" / "main.md"
    main_md.write_text(main_md.read_text(encoding="utf-8").replace(
        words, f"{words} A sentence added since.", 1), encoding="utf-8")  # fmt: skip
    later = built(project)
    assert later["paper"]["notes"]["built_from"] != first["paper"]["notes"]["built_from"]
    said = imported(project, saved(later, [note(name, text[:40])]), capsys)
    assert len(record_of(project, first)["findings"]) == 1
    assert not record_path(load_project(project)[0], later["paper"]["notes"]["built_from"],
                           False, "Ada Example").exists()  # fmt: skip
    assert "1 note(s) from the page filed already in" in said, said


def _later(project: Path) -> tuple[dict, str, str]:
    """A note on the third paragraph imported from the page; then another paragraph changed and
    the page built again. The page first built, and the note's paragraph."""
    first = built(project)
    tagged = [(n, t) for n, (path, t, _s) in tagged_paragraphs(load_project(project)[0]).items()
              if path.name == "main.md"]  # fmt: skip
    (_changed, words), (name, text) = tagged[0], tagged[2]
    imported(project, saved(first, [note(name, text[:40])]), _Quiet())
    main_md = project / "manuscript" / "main.md"
    main_md.write_text(main_md.read_text(encoding="utf-8").replace(
        words, f"{words} A sentence added since.", 1), encoding="utf-8")  # fmt: skip
    return first, name, text


class _Quiet:
    """Stands in for capsys where what is printed is not read."""

    def readouterr(self) -> SimpleNamespace:
        return SimpleNamespace(out="", err="")


@pytest.mark.parametrize("renamed", [False, True], ids=["in-place", "renamed"])
def test_no_note_is_filed_while_a_record_that_cannot_be_read_names_one(
    project: Path, capsys: pytest.CaptureFixture[str], renamed: bool
) -> None:
    """Whether a note was filed already in a record that cannot be read cannot be told where its
    identifier is in it, so none of the file's notes is filed until it is put right (round 2 of
    #1176: the note was filed a second time under the later build). The record is found by the
    identifiers in its text, whatever its name (round 1 of #1179: a record renamed by hand was
    passed over, and the note filed again)."""
    first, name, text = _later(project)
    path = record_path(load_project(project)[0], first["paper"]["notes"]["built_from"], False,
                       "Ada Example")  # fmt: skip
    if renamed:
        path = path.rename(path.with_name("ada.yaml"))
    path.write_text(path.read_text(encoding="utf-8") + "\nfindings: [\n", encoding="utf-8")
    later = built(project)
    capsys.readouterr()
    assert main(["checker", "import", str(project), "--answers",
                 str(_send(project, "answers-ada-2.json", saved(later, [note(name, text[:40])])))
                 ]) == 1  # fmt: skip
    said = capsys.readouterr().out
    assert not record_path(load_project(project)[0], later["paper"]["notes"]["built_from"],
                           False, "Ada Example").exists()  # fmt: skip
    assert f"notes from the page not filed in {path.relative_to(project).as_posix()}" in said
    assert "cannot be read" in said, said


def test_a_record_that_cannot_be_read_and_names_none_of_the_notes_holds_back_only_its_own(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A record that cannot be read, and in whose text none of the file's notes is named, cannot
    hold one of them: the notes are filed, and the record is left as it is (Basile, 2026-12-18,
    round 1 of #1179). Those its own build would put in it are not, as a Word comment's are not:
    it cannot be written to, and the import, which filed the other, says so and returns 0 as for
    any file of which something counted (round 1 of #1180)."""
    page = built(project)
    elsewhere = project / "review" / "comments" / "manuscript-elsewhere" / "ada-example.yaml"
    own = record_path(load_project(project)[0], page["paper"]["notes"]["built_from"], False,
                      "Ada Example")  # fmt: skip
    for broken in (elsewhere, own):
        broken.parent.mkdir(parents=True, exist_ok=True)
        broken.write_bytes(b"findings: [\n")
    name, text = first_paragraph(project)
    other = "cd" * 32
    capsys.readouterr()
    assert main(["checker", "import", str(project), "--answers", str(_send(
        project, "answers-ada.json", saved(page, [
            note(name, text[:40]),
            note(name, text[:40], ident="0f" * 8, built_from=other),
        ])))]) == 0  # fmt: skip
    said = capsys.readouterr().out
    assert f"not filed in {own.relative_to(project).as_posix()}" in said, said
    filed = record_path(load_project(project)[0], other, False, "Ada Example")
    assert [f["key"] for f in yaml.safe_load(filed.read_text(encoding="utf-8"))["findings"]] == [
        f"page:{'0f' * 8}"]
    assert elsewhere.read_bytes() == own.read_bytes() == b"findings: [\n"


def test_a_note_filed_in_a_record_moved_by_hand_is_known_there(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A record moved or renamed by hand is where the note is filed: it is not filed again
    where the record was, nor beside it (round 2 of #1176)."""
    first, name, text = _later(project)
    path = record_path(load_project(project)[0], first["paper"]["notes"]["built_from"], False,
                       "Ada Example")  # fmt: skip
    moved = path.parent.with_name("manuscript-elsewhere") / path.name
    moved.parent.mkdir()
    path.rename(moved)
    later = built(project)
    said = imported(project, saved(later, [note(name, text[:40])]), capsys)
    assert not path.exists()
    assert not record_path(load_project(project)[0], later["paper"]["notes"]["built_from"],
                           False, "Ada Example").exists()  # fmt: skip
    assert ("1 note(s) from the page filed already in "
            "review/comments/manuscript-elsewhere/ada-example.yaml, not again") in said, said


def _key(page: str, person: str) -> str:
    """The key the browser keeps a person's notes under, of a page's identifier or its place."""
    return hashlib.sha256(f"{page}\n{person}".encode()).hexdigest()[:12]


def test_the_notes_are_kept_under_the_paper_and_the_person_wherever_it_is_built(
    project: Path, tmp_path: Path
) -> None:
    """The browser keeps a co-author's notes under the person and the first page the project's
    register records, which is committed with the project and never rewritten (Basile,
    2026-12-18, round 1 of #1176): the same paper built again, from a moved folder or another
    computer's copy, keeps them; another paper never shares them."""
    first = built(project)
    again = built(project)
    elsewhere = tmp_path / "moved"
    shutil.copytree(project, elsewhere)
    moved = built(elsewhere)
    other = tmp_path / "another"
    shutil.copytree(project, other)
    (other / "checks" / "bundles.csv").unlink()
    another = built(other)
    assert first["notes"] == again["notes"] == moved["notes"] != another["notes"]
    assert first["notes"] == _key(first["bundle"], "Ada Example")
    assert another["notes"] == _key(another["bundle"], "Ada Example")


def test_the_page_reads_the_notes_of_the_first_page_of_another_clone(
    project: Path, tmp_path: Path
) -> None:
    """Two clones that each built a page before their registers were merged each kept the notes
    under their own first page. After the merge one of them is no longer first, and the page
    reads the notes kept under every other page the register records, to bring them under its
    own key (Basile, 2026-12-18, round 1 of #1179)."""
    register = Path("checks") / "bundles.csv"
    assert not (project / register).exists()
    clone = tmp_path / "clone"
    shutil.copytree(project, clone)
    ours, theirs = built(project), built(clone)
    header, *our_rows = (project / register).read_text(encoding="utf-8").splitlines(True)
    _header, *their_rows = (clone / register).read_text(encoding="utf-8").splitlines(True)
    for root, rows in ((project, their_rows + our_rows), (clone, their_rows + our_rows)):
        (root / register).write_text(header + "".join(rows), encoding="utf-8")
    ours_after, theirs_after = built(project), built(clone)
    assert ours_after["notes"] == theirs_after["notes"] == theirs["notes"] != ours["notes"]
    assert ours["notes"] in ours_after["notes_earlier"]
    assert ours["notes"] in theirs_after["notes_earlier"]
    assert ours_after["notes"] not in ours_after["notes_earlier"]


def test_a_page_reads_the_key_of_its_place_only_where_the_project_built_it_there(
    project: Path, tmp_path: Path
) -> None:
    """A page of #1176 kept the notes under its place and the person, which a page of another
    project written to the same file shares. A page reads that key only where this project's
    register records a page at the same file before it (Basile, 2026-12-18, round 1 of
    #1179)."""
    outside = tmp_path / "pages" / "ada.html"

    def page_at(out: Path) -> dict:
        assert main(["checker", "build", str(project), "--for", "Ada Example", "-o", str(out)]) == 0
        return _page(out)

    first = page_at(outside)
    place = _key(outside.resolve(), "Ada Example")
    assert place not in first["notes_earlier"]
    again = page_at(outside)
    assert place in again["notes_earlier"]
    elsewhere = tmp_path / "pages" / "ada-2.html"
    assert _key(elsewhere.resolve(), "Ada Example") not in page_at(elsewhere)["notes_earlier"]


def test_the_key_of_a_page_s_place_is_the_person_s_it_is_built_for(
    project: Path, tmp_path: Path
) -> None:
    """The register refuses a page for another person at a file whose last page was not
    theirs, but a register merged from clones, or edited by hand, can record another person's
    page at the file before. The key of the place is the one of the person the page is built
    for, so no one else's notes are read (round 1 of #1180)."""
    outside = tmp_path / "pages" / "page.html"
    assert main(["checker", "build", str(project), "--for", "Ada Example",
                 "-o", str(outside)]) == 0  # fmt: skip
    register = project / "checks" / "bundles.csv"
    header, *rows = register.read_text(encoding="utf-8").splitlines(True)
    ada = _page(outside)["bundle"]
    bob = rows[-1].replace("Ada Example", "Bob Example").replace(ada, "b0b" * 4)
    register.write_text(header + "".join(rows) + bob, encoding="utf-8")
    assert main(["checker", "build", str(project), "--for", "Bob Example", "-o", str(outside)]) == 0
    earlier = _page(outside)["notes_earlier"]
    assert _key(outside.resolve(), "Bob Example") in earlier
    assert _key(outside.resolve(), "Ada Example") not in earlier


def test_a_note_an_earlier_page_made_and_a_later_did_not_place_keeps_its_build(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A later page sends the notes its person made on an earlier one. Those it could not place
    again come with the build they were made on: filed in that build's record, and with no
    paragraph, since the file's record of paragraphs is the later build's."""
    page = built(project)
    name, text = first_paragraph(project)
    earlier = "ab" * 32
    imported(project, saved(page, [note(name, text[:40], built_from=earlier)]), capsys)
    path = record_path(load_project(project)[0], earlier, False, "Ada Example")
    (filed,) = yaml.safe_load(path.read_text(encoding="utf-8"))["findings"]
    assert filed["unmatched"] is True and "where" not in filed
    assert yaml.safe_load(path.read_text(encoding="utf-8"))["built_from"] == earlier


@pytest.mark.parametrize("block", ["heading", "caption", "table", "list item", "quotation",
                                   "reference list", "text"])  # fmt: skip
def test_a_note_on_another_block_keeps_its_kind_and_its_words(
    project: Path, capsys: pytest.CaptureFixture[str], block: str
) -> None:
    page = built(project)
    imported(project, saved(page, [note("", "Methods", block=block)]), capsys)
    (filed,) = record_of(project, page)["findings"]
    assert filed["block"] == block and filed["anchored"] == "Methods" and "where" not in filed


@pytest.mark.parametrize("block", ["list item", "quotation", "caption"])
def test_a_note_of_another_kind_is_not_placed_by_an_identifier_it_names(
    project: Path, capsys: pytest.CaptureFixture[str], block: str
) -> None:
    """A note is placed by its paragraph's identifier only on a paragraph, as a Word comment is
    (`filed_comments.threads`): the build tags no paragraph in a list or a quotation
    (`roundtrip.tag`), and the page sends an identifier with no other kind. One a file names
    anyway is filed by its kind and its words (round 1 of #1176)."""
    page = built(project)
    name, text = first_paragraph(project)
    imported(project, saved(page, [note(name, text[:40], block=block)]), capsys)
    (filed,) = record_of(project, page)["findings"]
    assert filed["block"] == block and filed["anchored"] == text[:40]
    assert "where" not in filed and "paragraph_sha256" not in filed and "unmatched" not in filed


def test_a_note_on_the_supplement_is_filed_with_the_supplement(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    page = built(project)
    name, text = first_paragraph(project, supplementary=True)
    imported(project, saved(page, [note(name, text[:40], document="supplementary")]), capsys)
    (filed,) = record_of(project, page, supplementary=True)["findings"]
    assert filed["where"] == name and filed["paragraph_sha256"] == digest(text)
    assert not record_path(load_project(project)[0], page["paper"]["notes"]["built_from"],
                           False, "Ada Example").exists()  # fmt: skip


@pytest.mark.parametrize(
    ("changed", "said"),
    [
        ({"notes": [note("", "x", document="elsewhere")]}, "document"),
        ({"notes": [note("", "x", block="sidebar")]}, "block"),
        ({"notes": [note("", "x", ident="")]}, "id"),
        ({"notes": [note("", "x", ident="../../x")]}, "id"),
        ({"notes": [{**note("", "x"), "text": 3}]}, "text"),
        ({"built_from": ""}, "built from"),
        ({"built_from": "../../elsewhere"}, "built from"),
        ({"notes": [note("", "x", built_from="../x")]}, "built from"),
        ({"paragraphs": ["not", "a", "record"]}, "paragraphs"),
        ({"paragraphs": {"mg-p-maincbb16c-2": "x"}}, "paragraphs"),
        ({"paragraphs": {"mg-p-maincbb16c-2": "6e4c3a26.3a80e4.566ebb.00"}}, "paragraphs"),
        ({"paragraphs": {"elsewhere": "6e4c3a26.3a80e4.566ebb"}}, "paragraphs"),
    ],
)
def test_a_note_not_of_the_page_s_shape_refuses_the_file(
    project: Path, capsys: pytest.CaptureFixture[str], changed: dict, said: str
) -> None:
    """Refused before anything from any file is recorded, as an answer of the wrong shape is."""
    page = built(project)
    document = {**saved(page, [note("", "Methods", block="heading")]), **changed}
    capsys.readouterr()
    assert main(["checker", "import", str(project), "--answers",
                 str(_send(project, "answers-ada.json", document))]) == 2  # fmt: skip
    assert said in capsys.readouterr().err
    assert not (project / "review" / "comments").exists()


def test_an_answers_file_of_before_the_notes_is_still_read(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    page = built(project)
    item = page["items"][0]
    document = {**saved(page, []), "schema": "manuscript-guard/checking-answers/2",
                "answers": [{"id": item["id"], "digest": item["digest"], "status": "ok",
                             "note": "", "at": "2026-12-18T10:00:00+09:00"}]}  # fmt: skip
    for key in ("notes", "built_from", "paragraphs"):
        document.pop(key)
    said = imported(project, document, capsys)
    assert "1 decision(s) recorded" in said and "note" not in said.split("recorded")[1], said


def test_the_page_writes_its_notes_in_the_answers_file() -> None:
    """The page's own code: the schema it writes, and what each note carries."""
    from manuscript_guard.checking.answers import ANSWERS_SCHEMA
    from manuscript_guard.checking.bundle import TEMPLATE

    page = TEMPLATE.read_text(encoding="utf-8")
    assert ANSWERS_SCHEMA == "manuscript-guard/checking-answers/3"
    assert f'schema: "{ANSWERS_SCHEMA}"' in page
    fields = ("id", "document", "block", "where", "anchored", "text", "at", "built_from")
    assert f"const NOTE_FIELDS = {json.dumps(sorted(fields))};" in page
