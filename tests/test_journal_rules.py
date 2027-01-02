"""What is known of each rule of a journal's profile, a profile begun with no rule in it, and a
further page of the journal's instructions (R11's first part).

A rule can have its words on the page and still be wrong, so the profile keeps who confirmed it,
and `journal --json` gives each rule with what is known of it. A journal's rules stand on several
pages often enough that a quote is held to all of them.
"""

from __future__ import annotations

import json
import shutil
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml

from manuscript_guard import journal_rules
from manuscript_guard.cli import main
from manuscript_guard.contracts import load_project
from manuscript_guard.contracts._schema import read_structured, validate
from manuscript_guard.gates import check_journal
from manuscript_guard.gates.journal_quotes import (
    journal_checklist,
    manual_signables,
    page_digest,
    pages_of,
)
from manuscript_guard.sign_offs import digest_of

EXAMPLE = Path(__file__).resolve().parent.parent / "example"
PROFILES = Path("profiles") / "journals"
PROFILE = PROFILES / "demo-journal.yaml"
PAGE = PROFILES / "sources" / "demo-journal.txt"
SECOND = PROFILES / "sources" / "demo-journal+2.txt"
#: A page of article types, as a browser's table is stored: a cell to a line.
TYPES = (
    "Article types\n\nType\nAbstract\nMain text\nTables\n"
    "Original research\n250 words\n3,500 words\n5 tables\n"
    "Brief report\n150 words\n1,500 words\n2 tables\n"
)
WHERE = "https://example.invalid/demo-journal/types"
TODAY = date.today().isoformat()


@pytest.fixture(autouse=True)
def _one_day(monkeypatch: pytest.MonkeyPatch) -> None:
    """The day the commands write is the one these tests expect, though midnight come among them."""

    class Day(date):
        @classmethod
        def today(cls) -> date:
            return date.fromisoformat(TODAY)

    monkeypatch.setattr("manuscript_guard.journal_pages.date", Day)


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
def types(tmp_path: Path) -> Path:
    """The page of article types, as the author saved it."""
    saved = tmp_path / "types.txt"
    saved.write_text(TYPES, encoding="utf-8")
    return saved


def _add(root: Path, saved: Path, *words: str) -> int:
    return main(["journal", str(root), "--add", str(saved), "--url", WHERE, *words])


def _told(root: Path, capsys: pytest.CaptureFixture[str], *words: str, ends: int = 0) -> dict:
    capsys.readouterr()
    assert main(["journal", str(root), *words, "--json"]) == ends
    said = json.loads(capsys.readouterr().out)
    assert said["ok"] is (ends == 0) and (said["error"] is None) is (ends == 0)
    return said


def _rule(said: dict, key: str) -> dict:
    (found,) = [one for one in said["rules"] if one["rule"] == key]
    return found


def _change(root: Path, *edits: tuple[str, str]) -> None:
    text = (root / PROFILE).read_text(encoding="utf-8")
    for old, new in edits:
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    (root / PROFILE).write_text(text, encoding="utf-8")


def _say(root: Path, block: str, key: str, **entry: str) -> None:
    """Write a person's word into the profile, as PR 2's command will."""
    held = {"by": "Ada Example", "read_on": "2027-01-08", **entry}
    with (root / PROFILE).open("a", encoding="utf-8") as out:
        out.write(yaml.safe_dump({block: {key: held}}, allow_unicode=True))


def _confirm(root: Path, key: str) -> None:
    held = read_structured(root / PROFILE)
    digest = journal_rules.rule_digest(
        key, journal_rules.rules_of(held)[key], held["quotes"][key])  # fmt: skip
    _say(root, "confirmed", key, sha256=digest)


def _found(root: Path) -> list[tuple[str, str]]:
    project, _ = load_project(root)
    return [(one.code, str(one.message)) for one in check_journal(project).findings
            if one.code.startswith(("journal-quote", "journal-page", "journal-rule",
                                    "journal-profile"))]  # fmt: skip


# ------------------------------------------------------------------------- the five states


def test_each_rule_a_person_is_asked_about_is_given_once_stated_or_not(paper, capsys) -> None:
    said = _told(paper, capsys)
    asked = [one["rule"] for one in said["rules"] if one["asked"]]
    assert asked == list(journal_rules.ASKED) and len(set(asked)) == len(asked)
    assert {one["state"] for one in said["rules"]} == {"unconfirmed", "open"}
    assert _rule(said, "limits.abstract_words")["value"] == 300
    assert _rule(said, "limits.total_words") == {
        "rule": "limits.total_words", "asked": True, "state": "open", "value": None,
        "sha256": None, "quote": None, "places": [], "times": 0, "person": None,
        "proposals": []}  # fmt: skip


def test_a_rule_a_person_confirmed_is_unconfirmed_once_its_value_or_its_words_change(
    paper, capsys
) -> None:
    key = "limits.abstract_words"
    _confirm(paper, key)
    held = _rule(_told(paper, capsys), key)
    assert held["state"] == "confirmed"
    assert held["person"] == {"says": "confirmed", "by": "Ada Example", "on": "2027-01-08",
                              "stands": True, "of": None}  # fmt: skip
    written = (paper / PROFILE).read_text(encoding="utf-8")
    for old, new in (
        ("abstract_words: 300", "abstract_words: 250"),
        ("Abstracts should not exceed 300 words.", "not exceed 300 words"),
    ):
        _change(paper, (old, new))
        held = _rule(_told(paper, capsys), key)
        assert (held["state"], held["person"]["stands"]) == ("unconfirmed", False)
        (paper / PROFILE).write_text(written, encoding="utf-8")
    # The same words, folded in another way, are the same words.
    _change(paper, ('"Abstracts should not exceed 300 words."',
                    ">-\n    Abstracts should not\n    exceed 300 words."))  # fmt: skip
    assert _rule(_told(paper, capsys), key)["state"] == "confirmed"


def test_what_is_confirmed_of_the_style_is_its_name_and_its_numbering(paper, capsys) -> None:
    """The style's file is chosen for the build, and the page says nothing of it."""
    _confirm(paper, "references")
    _change(paper, ("  numbered: true\n", "  numbered: true\n  csl: vancouver\n"))
    held = _rule(_told(paper, capsys), "references")
    assert (held["state"], held["value"]) == (
        "confirmed", {"style_name": "Vancouver", "numbered": True})  # fmt: skip
    _change(paper, ('  style_name: "Vancouver"\n  numbered: true\n', ""))
    held = _rule(_told(paper, capsys), "references")
    assert (held["state"], held["value"], held["person"]["stands"]) == ("open", None, False)


def test_a_confirmed_rule_that_is_taken_out_is_open(paper, capsys) -> None:
    _confirm(paper, "limits.figures")
    _change(paper, ("  figures: 4\n", ""))
    held = _rule(_told(paper, capsys), "limits.figures")
    assert (held["state"], held["person"]["stands"]) == ("open", False)


def test_a_rule_somebody_found_none_of_is_open_once_a_page_changes(paper, types, capsys) -> None:
    key, page = "limits.keywords", (paper / PAGE).read_text(encoding="utf-8")
    _say(paper, "no_rule", key, page_sha256=page_digest(page), quote="any real journal's page")
    held = _rule(_told(paper, capsys), key)
    assert (held["state"], held["value"], held["quote"]) == (
        "none", None, "any real journal's page")  # fmt: skip
    assert held["person"]["says"] == "none" and held["places"][0]["line"] == 4
    # A page read again, and a page added, may each have the rule.
    (paper / PAGE).write_text(page + "Give three keywords.\n", encoding="utf-8")
    held = _rule(_told(paper, capsys), key)
    assert (held["state"], held["person"]["stands"]) == ("open", False)
    (paper / PAGE).write_text(page, encoding="utf-8")
    assert _rule(_told(paper, capsys), key)["state"] == "none"
    assert _add(paper, types) == 0
    assert _rule(_told(paper, capsys), key)["state"] == "open"


def test_a_page_that_is_not_here_is_the_one_the_profile_records(paper, capsys) -> None:
    """A copy of the project without the journal's text says what the project says."""
    digest = read_structured(paper / PROFILE)["page_sha256"]
    _say(paper, "no_rule", "limits.keywords", page_sha256=digest)
    (paper / PAGE).unlink()
    said = _told(paper, capsys)
    assert _rule(said, "limits.keywords")["state"] == "none"
    assert (said["pages"][0]["sha256"], said["pages"][0]["as_recorded"]) == (None, None)
    _change(paper, (f"page_sha256: {digest}\narticle_type", "article_type"))
    assert _rule(_told(paper, capsys), "limits.keywords")["state"] == "open"


def test_a_rule_that_is_in_the_profile_is_not_one_the_pages_do_not_have(paper, capsys) -> None:
    page = (paper / PAGE).read_text(encoding="utf-8")
    _say(paper, "no_rule", "limits.tables", page_sha256=page_digest(page))
    held = _rule(_told(paper, capsys), "limits.tables")
    assert (held["state"], held["value"], held["person"]["stands"]) == ("unconfirmed", 4, False)
    assert held["quote"] == "no more than four tables"


def test_what_the_profile_states_beside_the_list_is_given_and_marked(paper, capsys) -> None:
    _change(paper, ("structure:\n", "boxes:\n  - {id: cover-image, heading: '^cover$'}\n"
                    "figures:\n  source_url: https://example.invalid/artwork\n"
                    "  read_on: 2026-08-03\n  confirmed: true\n  supplementary: {formats: [tiff]}\n"
                    "structure:\n"),
            ("  figures: 4\n", "  figures: 4\n  main_text_includes: [boxes]\n"),
            ("  - id: funding\n", "  - id: cover-image\n    pattern: cover\n    why: asked\n"
             "  - id: funding\n"))  # fmt: skip
    said = _told(paper, capsys)
    beside = {one["rule"]: one for one in said["rules"] if not one["asked"]}
    assert set(beside) == {"boxes.cover-image", "figures.supplementary",
                           "limits.main_text_includes",
                           "required_statements.cover-image"}  # fmt: skip
    assert {one["state"] for one in beside.values()} == {None}
    assert beside["figures.supplementary"]["value"] == {"formats": ["tiff"]}
    assert said["manual"][0]["rule"] == "cover letter" and said["manual"][0]["times"] == 1


# -------------------------------------------------------------- where the words stand


def test_the_words_are_given_with_the_lines_around_them(paper, types, capsys) -> None:
    """A cell of a table is a line of its own: "150 words" says nothing without the row's name."""
    assert _add(paper, types) == 0
    _change(paper, ('limits.abstract_words: "Abstracts should not exceed 300 words."',
                    'limits.abstract_words: "150 WORDS"'))  # fmt: skip
    (place,) = _rule(_told(paper, capsys), "limits.abstract_words")["places"]
    assert place == {
        "page": SECOND.as_posix(), "line": 12, "last_line": 12,
        "before": "Tables\nOriginal research\n250 words\n3,500 words\n5 tables\nBrief report\n",
        "words": "150 words", "after": "\n1,500 words\n2 tables\n",
    }  # fmt: skip


def test_words_across_lines_and_in_other_marks_are_found_where_they_are(paper, capsys) -> None:
    page = ("Une page.\n\nTitle\u00a0: \u201cno more than\n"
            "  120\u2013130   characters\u201d, \ufb01nally.\n")  # fmt: skip
    (paper / PAGE).write_text(page, encoding="utf-8")
    _change(paper, ('"Cite no more than 50 references."',
                    "'\"No more than 120-130 characters\", finally.'"))  # fmt: skip
    (place,) = _rule(_told(paper, capsys), "limits.references")["places"]
    assert (place["line"], place["last_line"]) == (3, 4)
    assert place["words"] == page[page.index("\u201c") : -1]
    assert place["before"] + place["words"] + place["after"] == page


def test_words_that_stand_in_many_places_say_how_many(paper, capsys) -> None:
    (paper / PAGE).write_text("Give 50 of them, not 150 or 500.\n" * 9, encoding="utf-8")
    _change(paper, ('"Cite no more than 50 references."', '"50"'))
    held = _rule(_told(paper, capsys), "limits.references")
    assert held["times"] == 9
    assert [one["line"] for one in held["places"]] == [1, 2, 3, 4, 5]


def test_a_page_on_one_line_gives_no_more_of_itself_than_it_should(paper, capsys) -> None:
    (paper / PAGE).write_text(
        "word " * 5000 + "Cite no more than 50 references. " + "word " * 5000, encoding="utf-8")
    (place,) = _rule(_told(paper, capsys), "limits.references")["places"]
    assert (len(place["before"]), len(place["after"])) == (600, 600)


def test_a_key_on_a_saved_page_is_not_shown_beside_the_words(paper, capsys) -> None:
    """Whole or not: the text around the words may be cut in the middle of it."""
    key = "ghp_" + "a7Kd92LmQx41ZtRv" + "Bn63WsYe08HuJp5cTg2f"
    for text in (f"{key}\nCite no more than 50 references.\n",
                 f"{key} {'word ' * 117}Cite no more than 50 references.\n"):  # fmt: skip
        (paper / PAGE).write_text(text, encoding="utf-8")
        (place,) = _rule(_told(paper, capsys), "limits.references")["places"]
        assert "cTg2f" not in place["before"] and "[key withheld]" in place["before"]


# ------------------------------------------------------------------- a profile begun


def _begin(root: Path, *words: str, slug: str = "journal-of-examples") -> int:
    return main(["journal", str(root), "--begin", slug, *words])


NAMED = ("--name", "Journal d'exemples : \u00e9tudes", "--url", "https://example.invalid/authors?a=1#b")


def test_a_profile_is_begun_with_no_rule_in_it(paper, types, capsys) -> None:
    said = _told(paper, capsys, "--begin", "journal-of-examples", *NAMED, "--store", str(types))
    path = paper / PROFILES / "journal-of-examples.yaml"
    held = read_structured(path)
    assert held == {
        "schema": "manuscript-guard/journal/1", "name": NAMED[1], "source_url": NAMED[3],
        "retrieved_on": TODAY, "page_sha256": page_digest(TYPES),
    }  # fmt: skip
    assert validate(held, "journal", path).ok
    assert {one["state"] for one in said["rules"]} == {"open"}
    assert said["profile"]["slug"] == "journal-of-examples"
    assert said["target_journal"] == "demo-journal"
    assert [one["what"] for one in said["wrote"]] == ["profile", "page"]
    assert said["pages"][0]["as_recorded"] is True
    # The paper is held to nothing by it.
    text = (paper / "paper.yaml").read_text(encoding="utf-8")
    (paper / "paper.yaml").write_text(
        text.replace("target_journal: demo-journal", "target_journal: journal-of-examples"),
        encoding="utf-8")  # fmt: skip
    project, _ = load_project(paper)
    assert project.target_journal == "journal-of-examples"
    assert {one.code for one in check_journal(project).findings} <= {
        "english-variant-undeclared", "word-counts"}  # fmt: skip


def test_a_profile_is_begun_without_its_page(paper, capsys) -> None:
    assert _begin(paper, *NAMED) == 0
    assert "target_journal: journal-of-examples" in capsys.readouterr().out
    assert "page_sha256" not in read_structured(paper / PROFILES / "journal-of-examples.yaml")


@pytest.mark.parametrize(
    ("slug", "name", "address", "said"),
    [
        ("../elsewhere", "A", "https://a.invalid", "cannot name a profile"),
        ("a/b", "A", "https://a.invalid", "cannot name a profile"),
        ("", "A", "https://a.invalid", "cannot name a profile"),
        ("nul", "A", "https://a.invalid", "cannot name a profile"),
        ("template", "A", "https://a.invalid", "cannot name a profile"),
        ("ends.", "A", "https://a.invalid", "cannot name a profile"),
        ("journal", " ", "https://a.invalid", "one line of text"),
        ("journal", "A\nlimits: {tables: 1}", "https://a.invalid", "one line of text"),
        ("journal", "A", "a.invalid/authors", "not the address of a page"),
        ("journal", "A", "file:///C:/page.html", "not the address of a page"),
        ("journal", "A", "https://a.invalid/two words", "not the address of a page"),
    ],
)
def test_a_profile_is_not_begun_from_what_names_none(
    paper, capsys, slug, name, address, said
) -> None:
    before = sorted(one.name for one in paper.rglob("*"))
    told = _told(paper, capsys, "--begin", slug, "--name", name, "--url", address, ends=2)
    assert told["error"]["code"] == "refused" and said in told["error"]["says"]
    assert told["wrote"] == [] and sorted(one.name for one in paper.rglob("*")) == before


def test_a_profile_that_is_there_is_not_begun_again(paper, types, capsys) -> None:
    before = (paper / PROFILE).read_bytes(), (paper / PAGE).read_bytes()
    told = _told(paper, capsys, "--begin", "demo-journal", *NAMED, "--store", str(types), ends=2)
    assert told["error"]["code"] == "already-there" and told["profile"]["slug"] == "demo-journal"
    assert ((paper / PROFILE).read_bytes(), (paper / PAGE).read_bytes()) == before


def test_a_page_refused_leaves_no_profile_behind(paper, tmp_path, capsys) -> None:
    empty = tmp_path / "check.txt"
    empty.write_text("...\n", encoding="utf-8")
    path = paper / PROFILES / "journal-of-examples.yaml"
    for saved, code in ((empty, "page"), (tmp_path / "gone.html", "page")):
        told = _told(paper, capsys, "--begin", path.stem, *NAMED, "--store", str(saved), ends=2)
        assert told["error"]["code"] == code and not path.exists()
    # The page of a profile that was deleted is not written over unasked.
    left = path.parent / "sources" / f"{path.stem}.txt"
    left.write_text("An earlier page.\n", encoding="utf-8")
    saved = tmp_path / "page.txt"
    saved.write_text(TYPES, encoding="utf-8")
    words = ("--begin", path.stem, *NAMED, "--store", str(saved))
    assert _told(paper, capsys, *words, ends=2)["error"]["code"] == "another-page"
    assert not path.exists() and left.read_text(encoding="utf-8") == "An earlier page.\n"
    _told(paper, capsys, *words, "--replace")
    assert path.exists() and left.read_text(encoding="utf-8") == TYPES


# --------------------------------------------------------------------- a further page


def test_a_profile_that_cannot_be_written_leaves_no_page_behind(
    paper, types, capsys, monkeypatch
) -> None:
    opened = Path.open

    def full(self: Path, mode: str = "r", *given: Any, **named: Any) -> Any:
        if mode == "x" and self.suffix == ".yaml":
            raise OSError(28, "No space left on device")
        return opened(self, mode, *given, **named)

    before = sorted(one.name for one in paper.rglob("*"))
    monkeypatch.setattr(Path, "open", full)
    told = _told(paper, capsys, "--begin", "a-journal", *NAMED, "--store", str(types), ends=2)
    assert told["error"]["code"] == "refused" and "No space left" in told["error"]["says"]
    assert sorted(one.name for one in paper.rglob("*")) == before


def test_a_further_page_is_stored_beside_the_first_and_listed(paper, types, capsys) -> None:
    first, before = (paper / PAGE).read_bytes(), (paper / PROFILE).read_text(encoding="utf-8")
    said = _told(paper, capsys, "--add", str(types), "--url", WHERE)
    assert (paper / PAGE).read_bytes() == first
    assert (paper / SECOND).read_text(encoding="utf-8") == TYPES
    after = (paper / PROFILE).read_text(encoding="utf-8")
    assert after.startswith(before)
    held = read_structured(paper / PROFILE)
    assert held["pages"] == [
        {"page_file": SECOND.as_posix(), "source_url": WHERE, "retrieved_on": TODAY,
         "page_sha256": page_digest(TYPES)}]  # fmt: skip
    assert validate(held, "journal", paper / PROFILE).ok
    assert [(one["path"], one["kind"], one["source_url"], one["as_recorded"])
            for one in said["pages"]] == [
        (PAGE.as_posix(), "instructions", held["source_url"], True),
        (SECOND.as_posix(), "further", WHERE, True)]  # fmt: skip
    assert [one["what"] for one in said["wrote"]] == ["page", "profile"]
    assert _found(paper) == []
    # A third goes after it.
    types.write_text("Another page of theirs.\n", encoding="utf-8")
    assert main(["journal", str(paper), "--add", str(types), "--url", WHERE + "#3"]) == 0
    assert [one["page_file"][-6:] for one in read_structured(paper / PROFILE)["pages"]] == [
        "+2.txt", "+3.txt"]  # fmt: skip


def test_a_quote_is_held_to_all_the_pages_and_has_to_be_whole_on_one(paper, types, capsys) -> None:
    assert _add(paper, types) == 0
    quote = 'limits.tables: "no more than four tables"'
    _change(paper, ("  tables: 4\n", "  tables: 2\n"), (quote, 'limits.tables: "2 tables"'))
    assert _found(paper) == []
    # The end of one page and the start of the next are not a sentence.
    (paper / SECOND).write_text("2 tables\n" + TYPES, encoding="utf-8")
    _change(paper, ('"2 tables"', '"every submission. 2 tables"'),
            (page_digest(TYPES), page_digest("2 tables\n" + TYPES)))  # fmt: skip
    ((code, said),) = _found(paper)
    assert code == "journal-quote-not-on-page"
    assert "any of the 2 stored pages" in said and "limits.tables" in said


def test_a_page_changed_or_gone_is_said_of_that_page(paper, types, capsys) -> None:
    assert _add(paper, types) == 0
    _change(paper, ("  tables: 4\n", "  tables: 2\n"),
            ('"no more than four tables"', '"2 tables"'))  # fmt: skip
    (paper / SECOND).write_text(TYPES + "More.\n", encoding="utf-8")
    ((code, said),) = _found(paper)
    assert code == "journal-page-changed" and SECOND.as_posix() in said
    # Where a page is not there, what is on no other may be on it: that is said, and no more.
    (paper / SECOND).unlink()
    ((code, said),) = _found(paper)
    assert code == "journal-page-not-stored" and SECOND.as_posix() in said


def test_a_block_that_names_a_page_of_its_own_keeps_it(paper, types, capsys) -> None:
    """The sharing policy's words are held to its page, though a page of the instructions has them;
    and a further page that a block names holds the block's words, and no other page does."""
    own = paper / PROFILES / "sources" / "sharing.txt"
    own.write_text("Share the preprint anywhere.\n", encoding="utf-8")
    assert _add(paper, types) == 0
    _change(paper, ("structure:\n", "sharing:\n"
                    f"  page_file: {own.relative_to(paper).as_posix()}\n"
                    f"  page_sha256: {page_digest(own.read_text(encoding='utf-8'))}\n"
                    "  preprint: {where: [personal-site]}\nstructure:\n"),
            ("quotes:\n", 'quotes:\n  sharing.preprint: "Brief report"\n'))  # fmt: skip
    ((code, said),) = _found(paper)
    assert code == "journal-quote-not-on-page" and "the page of sharing" in said
    _change(paper, (own.relative_to(paper).as_posix(), SECOND.as_posix()),
            (page_digest(own.read_text(encoding="utf-8")), page_digest(TYPES)))  # fmt: skip
    assert _found(paper) == []
    said = _told(paper, capsys)
    assert [(one["kind"], one["blocks"]) for one in said["pages"]] == [
        ("instructions", []), ("further", ["sharing"])]  # fmt: skip
    _change(paper, ('"Brief report"', '"Cite no more than 50 references."'))
    ((code, _said),) = _found(paper)
    assert code == "journal-quote-not-on-page"


def test_the_journal_s_other_pages_are_read_again_and_replaced(paper, types, capsys) -> None:
    assert _add(paper, types) == 0
    _change(paper, ("  tables: 4\n", "  tables: 2\n"),
            ('"no more than four tables"', '"2 tables"'))  # fmt: skip
    types.write_text(TYPES.replace("2 tables", "3 tables"), encoding="utf-8")
    capsys.readouterr()
    named = ["--page", SECOND.as_posix()]
    assert main(["journal", str(paper), "--reread", str(types), *named]) == 1
    out = capsys.readouterr().out
    # The rules another page holds are not read against this one.
    assert "NOT on the page    limits.tables" in out and "limits.abstract_words" not in out
    assert "in the profile's pages." in out and "today's retrieved_on" in out
    assert main(["journal", str(paper), "--store", str(types), "--replace", *named]) == 0
    assert "record in the profile's pages:" in capsys.readouterr().out
    assert (paper / SECOND).read_text(encoding="utf-8") == types.read_text(encoding="utf-8")
    # The first page is read again without the rule that stands on the second.
    (paper / SECOND).write_text(TYPES, encoding="utf-8")
    types.write_text("Nothing of it is left.\n", encoding="utf-8")
    assert main(["journal", str(paper), "--reread", str(types)]) == 1
    out = capsys.readouterr().out
    assert "limits.abstract_words" in out and "limits.tables" not in out


def test_a_page_read_long_ago_is_said_by_its_address(paper, types, capsys) -> None:
    assert _add(paper, types) == 0
    _change(paper, (f"retrieved_on: {TODAY}", "retrieved_on: 2020-01-02"))
    ((code, said),) = _found(paper)
    assert code == "journal-profile-stale" and WHERE in said and "2020-01-02" in said


def test_a_page_added_asks_for_the_sign_off_again_and_a_profile_of_one_page_keeps_it(
    paper, types
) -> None:
    project, _ = load_project(paper)
    (before,) = manual_signables(project)
    held = read_structured(paper / PROFILE)
    rules = [[one["rule"], one["quote"]] for one in held["manual"]]
    assert before.digest == digest_of("G4/journal-manual/demo-journal", rules, held["page_sha256"])
    assert _add(paper, types) == 0
    project, _ = load_project(paper)
    (after,) = manual_signables(project)
    assert after.digest != before.digest
    assert f"and from {WHERE} on {TODAY}" in str(journal_checklist(project))


def test_a_page_the_profile_has_is_not_added_again(paper, types, tmp_path, capsys) -> None:
    again = tmp_path / "again.txt"
    shutil.copy2(paper / PAGE, again)
    assert "stored already" in _told(paper, capsys, "--add", str(again), "--url", WHERE, ends=2)[
        "error"]["says"]  # fmt: skip
    assert _add(paper, types) == 0
    before = (paper / PROFILE).read_bytes()
    types.write_text(TYPES + "Changed since.\n", encoding="utf-8")
    told = _told(paper, capsys, "--add", str(types), "--url", WHERE, ends=2)
    assert told["error"]["code"] == "already-there"
    assert f"--replace --page {SECOND.as_posix()}" in told["error"]["says"]
    assert (paper / PROFILE).read_bytes() == before
    assert not (paper / PROFILES / "sources" / "demo-journal+3.txt").exists()


@pytest.mark.parametrize(
    ("change", "code", "said"),
    [
        (("schema: manuscript-guard/journal/1", "schema: &a manuscript-guard/journal/1"),
         "refused", "an anchor"),
        (("limits:\n", "pages: [{page_file: p.txt, source_url: https://a.invalid, "
          "retrieved_on: 2026-01-01}]\nlimits:\n"), "refused", "between brackets"),
        (("limits:\n", "nothing_of_ours: 1\nlimits:\n"), "refused", "nothing_of_ours"),
    ],
)  # fmt: skip
def test_a_profile_that_cannot_be_written_safely_is_left_as_it_was(
    paper, types, capsys, change, code, said
) -> None:
    _change(paper, change)
    before = (paper / PROFILE).read_bytes()
    told = _told(paper, capsys, "--add", str(types), "--url", WHERE, ends=2)
    assert told["error"]["code"] == code and said in told["error"]["says"]
    assert "`set`" not in told["error"]["says"]
    assert (paper / PROFILE).read_bytes() == before and not (paper / SECOND).exists()


def test_no_page_is_added_to_a_profile_outside_the_project(paper, types, capsys) -> None:
    """`target_journal` is a name, and one that leads out of the project's folder names a file that
    is somebody else's."""
    shared = paper.parent / "shared.yaml"
    shared.write_bytes((paper / PROFILE).read_bytes())
    (paper / PROFILES / "sources" / "../../../shared.txt").resolve().write_bytes(
        (paper / PAGE).read_bytes())
    text = (paper / "paper.yaml").read_text(encoding="utf-8")
    (paper / "paper.yaml").write_text(
        text.replace("target_journal: demo-journal", "target_journal: ../../../shared"),
        encoding="utf-8")  # fmt: skip
    before = {one: one.read_bytes() for one in paper.parent.rglob("*") if one.is_file()}
    told = _told(paper, capsys, "--add", str(types), "--url", WHERE, ends=2)
    assert told["error"]["code"] == "refused" and "in the project" in told["error"]["says"]
    assert {one: one.read_bytes() for one in paper.parent.rglob("*") if one.is_file()} == before


@pytest.mark.parametrize("added_first", [True, False])
def test_a_further_page_and_another_profile_s_page_are_never_one_file(
    paper, types, tmp_path, capsys, added_first
) -> None:
    """Whichever comes first, and whatever number the other journal's name ends with."""
    letters = tmp_path / "letters.txt"
    letters.write_text("A letter has at most 900 words.\n", encoding="utf-8")
    others = ("demo-journal-2", "demo-journal_2", "demo-journal.2", "demo-journal2")

    def begun() -> None:
        for slug in others:
            assert main(["journal", str(paper), "--begin", slug, *NAMED]) == 0
            project, _ = load_project(paper)
            held = read_structured(paper / PROFILES / f"{slug}.yaml")
            assert not pages_of(project, slug, held)[0].path.exists(), slug

    if not added_first:
        begun()
    assert _add(paper, types) == 0
    page = Path(read_structured(paper / PROFILE)["pages"][0]["page_file"])
    if added_first:
        begun()
    for slug in others:
        (paper / PROFILES / f"{slug}.yaml").unlink()
        said = _told(paper, capsys, "--begin", slug, *NAMED, "--store", str(letters))
        assert said["pages"][0]["as_recorded"] is True
    assert (paper / page).read_text(encoding="utf-8") == TYPES
    assert _found(paper) == []


def test_a_page_is_added_to_a_profile_and_to_a_first_page(paper, types, capsys) -> None:
    (paper / PAGE).rename(paper / PAGE.with_name("elsewhere.txt"))
    told = _told(paper, capsys, "--add", str(types), "--url", WHERE, ends=2)
    assert "first page" in told["error"]["says"] and not (paper / SECOND).exists()
    (paper / PROFILE).unlink()
    told = _told(paper, capsys, "--add", str(types), "--url", WHERE, ends=2)
    assert "--begin" in told["error"]["says"] and told["profile"] is None
    text = (paper / "paper.yaml").read_text(encoding="utf-8")
    (paper / "paper.yaml").write_text(
        text.replace("target_journal: demo-journal\n", ""), encoding="utf-8")  # fmt: skip
    told = _told(paper, capsys, "--add", str(types), "--url", WHERE, ends=2)
    assert told["error"]["code"] == "no-journal" and told["target_journal"] is None


def test_a_profile_changed_while_the_page_is_added_is_not_written_over(
    paper, types, capsys, monkeypatch
) -> None:
    from manuscript_guard import journal_pages

    free = journal_pages._free

    def saved_meanwhile(*given: Any) -> Path:
        with (paper / PROFILE).open("a", encoding="utf-8") as out:
            out.write("# the author's own line\n")
        return free(*given)

    monkeypatch.setattr(journal_pages, "_free", saved_meanwhile)
    told = _told(paper, capsys, "--add", str(types), "--url", WHERE, ends=2)
    assert told["error"]["code"] == "not-written" and "changed" in told["error"]["says"]
    assert "the author's own line" in (paper / PROFILE).read_text(encoding="utf-8")
    assert "pages" not in read_structured(paper / PROFILE) and not (paper / SECOND).exists()


# ------------------------------------------------------------------------ the command


def test_the_rules_are_said_in_lines(paper, types, capsys) -> None:
    _confirm(paper, "limits.abstract_words")
    capsys.readouterr()
    assert main(["journal", str(paper)]) == 0
    out = capsys.readouterr().out
    assert "demo-journal states 12 rule(s), 1 of them confirmed by a person" in out
    assert "  confirmed    limits.abstract_words  300  (Ada Example, 2027-01-08)" in out
    assert "  unconfirmed  references  Vancouver, numbered\n" in out
    assert "nobody has said anything of: limits.total_words, " in out


@pytest.mark.parametrize(
    ("words", "said"),
    [
        (["--begin", "a", "--name", "A"], "needs"),
        (["--begin", "a", "--url", "https://a.invalid"], "needs"),
        (["--add", "{page}"], "needs"),
        (["--name", "A"], "--begin"),
        (["--url", "https://a.invalid"], "--add"),
        (["--begin", "a", "--template", "b"], "one at a time"),
        (["--begin", "a", "--add", "{page}"], "one at a time"),
        (["--add", "{page}", "--store", "{page}"], "one at a time"),
        (["--add", "{page}", "--reread", "{page}"], "one at a time"),
        (["--template", "a"], "--json goes with"),
        (["--reread", "{page}"], "--json goes with"),
        (["--replace"], "--store"),
        (["--page", "a.txt"], "--reread"),
    ],
)
def test_options_that_do_not_go_together_are_said_as_data_too(
    paper, types, capsys, words, said
) -> None:
    before = {one: one.read_bytes() for one in paper.rglob("*") if one.is_file()}
    told = _told(paper, capsys, *(word.replace("{page}", str(types)) for word in words), ends=2)
    assert told["error"]["code"] == "options" and said in told["error"]["says"]
    assert {one: one.read_bytes() for one in paper.rglob("*") if one.is_file()} == before


def test_a_page_stored_is_told_with_the_rules_held_to_it(paper, types, capsys) -> None:
    told = _told(paper, capsys, "--store", str(types), ends=2)
    assert told["error"]["code"] == "another-page"
    assert _rule(told, "limits.references")["times"] == 1
    told = _told(paper, capsys, "--store", str(types), "--replace")
    assert told["wrote"] == [{"what": "page", "path": PAGE.as_posix()}]
    assert told["pages"][0]["as_recorded"] is False
    assert _rule(told, "limits.references")["times"] == 0
    assert _told(paper, capsys, "--store", str(types))["wrote"] == []


def test_a_profile_that_is_not_valid_says_why_and_a_paper_with_no_journal_is_no_fault(
    paper, capsys
) -> None:
    _change(paper, ("abstract_words: 300", "abstract_words: many"))
    told = _told(paper, capsys, ends=2)
    assert told["error"]["code"] == "profile" and "many" in told["profile"]["why_unread"]
    assert told["rules"] == [] and told["profile"]["name"] is None
    assert main(["journal", str(paper)]) == 0
    assert "cannot be read" in capsys.readouterr().out
    (paper / PROFILE).write_text("- a list\n", encoding="utf-8")
    assert _told(paper, capsys, ends=2)["error"]["code"] == "profile"
    (paper / PROFILE).unlink()
    told = _told(paper, capsys)
    assert (told["profile"], told["rules"], told["available"]) == (None, [], [])


def test_a_folder_that_is_no_project_is_said_as_data(tmp_path, capsys) -> None:
    told = _told(tmp_path, capsys, ends=2)
    assert told["error"]["code"] == "project" and told["target_journal"] is None


def test_pages_that_are_no_list_break_nothing(paper) -> None:
    """`journal --reread` and the gate read a profile somebody is still writing."""
    project, _ = load_project(paper)
    held = read_structured(paper / PROFILE)
    for wrong in (3, "a page", [3, None, {"source_url": "x"}], {}):
        assert len(pages_of(project, "demo-journal", {**held, "pages": wrong})) == 1
