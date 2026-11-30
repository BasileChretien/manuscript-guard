"""`sync-sources`: each cited work's copy taken from Zotero, against a fake Better BibTeX.

The fake answers `item.attachments` in the shapes Better BibTeX 9.0.71 (Zotero 9.0.6) gave
when probed on a real library on 2026-10-20: a list of `{open, path}`, `open` a
`zotero://open-pdf/library/items/<KEY>` link and `path` the file's absolute path, or `false`
for a link to a page or an attachment with no file; null for an item with no attachment; and
the JSON-RPC error -32602 "<key> not found" for a key the library does not hold. Of the 193
items of two title searches in that library, 69 had a file on this computer, 32 had only the
`.zotero-ft-cache` Zotero keeps of a file it has not downloaded here, and 92 had neither.
"""

from __future__ import annotations

import hashlib
import io
import json
from datetime import date
from pathlib import Path

import pytest
import yaml

from manuscript_guard.cli import main
from manuscript_guard.contracts import ContractError, load_project
from manuscript_guard.literature import copies, downloads
from manuscript_guard.zotero import ZoteroRefused, ZoteroUnavailable, client, reset_cache

PDF = b"%PDF-1.4\nthe article as published\n%%EOF\n"


@pytest.fixture(autouse=True)
def _fresh_client():
    reset_cache()
    yield
    reset_cache()


class Storage:
    """A Zotero data folder: `storage/<attachment key>/<file>`, as Zotero lays it out."""

    def __init__(self, root: Path) -> None:
        self.root = root / "Zotero" / "storage"
        self.count = 0

    def _item(self) -> tuple[str, Path]:
        self.count += 1
        item = f"ITEM{self.count:04d}"
        folder = self.root / item
        folder.mkdir(parents=True)
        return item, folder

    @staticmethod
    def _open(item: str) -> str:
        return f"zotero://open-pdf/library/items/{item}"

    def file(self, name: str, data: bytes) -> dict:
        item, folder = self._item()
        (folder / name).write_bytes(data)
        return {"open": self._open(item), "path": str(folder / name)}

    def text_only(self, name: str, text: str) -> dict:
        """A file Zotero has not downloaded to this computer: only its text is here."""
        item, folder = self._item()
        (folder / ".zotero-ft-cache").write_bytes(text.encode("utf-8"))
        return {"open": self._open(item), "path": str(folder / name)}

    def absent(self, name: str) -> dict:
        """A file Zotero has neither downloaded nor indexed here."""
        item, folder = self._item()
        return {"open": self._open(item), "path": str(folder / name)}

    def link(self) -> dict:
        item, _ = self._item()
        return {"open": self._open(item), "path": False}


class FakeBBT:
    """Answers `rpc(method, params, timeout)` for `item.attachments` and `user.groups`.

    `held` maps a library id (1 is the user's own) to the keys it holds and their answer.
    """

    def __init__(self, held: dict[int, dict[str, list | None]],
                 items: list[dict] | None = None) -> None:  # fmt: skip
        self.held = held
        self.items = items or []
        self.calls: list[tuple[str, object]] = []

    def __call__(self, method: str, params, timeout: int = 20):
        self.calls.append((method, params))
        if method == "user.groups":
            named = {1: "My Library", 4: "A group"}
            return [{"id": i, "name": named.get(i, f"Library {i}")}
                    for i in sorted({1, *self.held})]  # fmt: skip
        if method == "item.search":
            ((field, how, wanted),) = params[0]
            assert (field, how) == ("DOI", "contains")
            return [item for item in self.items if wanted in item.get("DOI", "").lower()]
        if method == "item.attachments":
            key = params[0]
            library = params[1] if len(params) > 1 else 1
            library = {"My Library": 1, "A group": 4}.get(library, library)
            if key not in self.held.get(library, {}):
                error = {"code": -32602, "message": f"{key} not found"}
                raise ZoteroRefused(f"Better BibTeX refused {method}: {error}", error)
            return self.held[library][key]
        raise AssertionError(f"unexpected call {method}")


@pytest.fixture
def paper(tmp_path: Path) -> Path:
    root = tmp_path / "paper"
    assert main(["init", str(root)]) == 0
    for page in (root / "manuscript").rglob("*.md"):
        page.unlink()
    return root


def cite(root: Path, *keys: str) -> None:
    sentences = "\n\n".join(f"This was reported before [@{key}]." for key in keys)
    (root / "manuscript" / "main.md").write_text(f"# Introduction\n\n{sentences}\n", "utf-8")


def sync(root: Path, monkeypatch, fake: FakeBBT, *, dry_run: bool = False):
    monkeypatch.setattr(client, "rpc", fake)
    return copies.sync(load_project(root)[0], dry_run=dry_run, today=date(2026, 10, 20))


def run(root: Path, monkeypatch, fake: FakeBBT, *extra: str) -> int:
    monkeypatch.setattr(client, "rpc", fake)
    return main(["sync-sources", str(root), *extra])


def sources(root: Path) -> Path:
    return root / "literature" / "sources"


def record(root: Path) -> dict:
    return yaml.safe_load((root / "literature" / copies.RECORD).read_text("utf-8"))


def by_key(outcomes) -> dict[str, list[copies.Outcome]]:
    found: dict[str, list[copies.Outcome]] = {}
    for one in outcomes:
        found.setdefault(one.key, []).append(one)
    return found


def test_a_cited_works_pdf_is_copied_under_its_key_and_recorded(paper, tmp_path, monkeypatch):
    zotero = Storage(tmp_path)
    cite(paper, "smith2020")
    attachment = zotero.file("Smith et al. - 2020 - A cohort.pdf", PDF)
    sync(paper, monkeypatch, FakeBBT({1: {"smith2020": [attachment]}}))

    assert (sources(paper) / "smith2020.pdf").read_bytes() == PDF
    held = record(paper)
    assert held["schema"] == copies.SCHEMA
    assert held["files"]["smith2020.pdf"] == {
        "key": "smith2020",
        "sha256": hashlib.sha256(PDF).hexdigest(),
        "bytes": len(PDF),
        "from": "zotero",
        "attachment": "ITEM0001",
        "copied": "2026-10-20",
    }
    text = (paper / "literature" / copies.RECORD).read_text("utf-8")
    assert str(tmp_path) not in text and "Zotero" + "/" not in text, "no path on this computer"


def test_a_saved_page_is_copied_beside_the_pdf(paper, tmp_path, monkeypatch):
    zotero = Storage(tmp_path)
    cite(paper, "smith2020")
    page = b"<html><body><p>The article as a page.</p></body></html>"
    held = [zotero.file("article.pdf", PDF), zotero.file("Snapshot.html", page)]
    sync(paper, monkeypatch, FakeBBT({1: {"smith2020": held}}))

    assert (sources(paper) / "smith2020.pdf").read_bytes() == PDF
    assert (sources(paper) / "smith2020.html").read_bytes() == page
    assert set(record(paper)["files"]) == {"smith2020.pdf", "smith2020.html"}


def test_zoteros_text_stands_in_for_a_file_not_on_this_computer(paper, tmp_path, monkeypatch):
    zotero = Storage(tmp_path)
    cite(paper, "jones2019")
    attachment = zotero.text_only("Jones - 2019.pdf", "The incidence was 2.6 per 1000.")
    (outcome,) = sync(paper, monkeypatch, FakeBBT({1: {"jones2019": [attachment]}}))

    stored = sources(paper) / "jones2019.txt"
    assert stored.read_text("utf-8") == "The incidence was 2.6 per 1000."
    assert record(paper)["files"]["jones2019.txt"]["from"] == "zotero-text"
    assert outcome.status == copies.COPIED and "Zotero's text" in outcome.said


def test_a_work_with_no_copy_is_listed_and_nothing_is_written(paper, tmp_path, monkeypatch, capsys):
    zotero = Storage(tmp_path)
    cite(paper, "linked2018", "bare2017", "away2016", "unknown2015")
    fake = FakeBBT(
        {1: {"linked2018": [zotero.link()], "bare2017": None, "away2016": [zotero.absent("a.pdf")]}}
    )
    assert run(paper, monkeypatch, fake) == 0

    assert not list(sources(paper).iterdir())
    assert not (paper / "literature" / copies.RECORD).exists()
    out = capsys.readouterr().out
    listed = out.split("No copy for 4 cited works")[1]
    for key, why in (
        ("linked2018", "a link"),
        ("bare2017", "no attachment"),
        ("away2016", "not on this computer"),
        ("unknown2015", "not in Zotero"),
    ):
        assert f"@{key}" in listed and why in listed, (key, why, out)


def test_a_key_held_by_a_group_library_is_copied_from_there(paper, tmp_path, monkeypatch):
    zotero = Storage(tmp_path)
    cite(paper, "group2020")
    fake = FakeBBT({1: {}, 4: {"group2020": [zotero.file("g.pdf", PDF)]}})
    sync(paper, monkeypatch, fake)

    assert (sources(paper) / "group2020.pdf").read_bytes() == PDF
    assert ("item.attachments", ["group2020", 4]) in fake.calls


def test_the_group_libraries_are_not_asked_for_a_key_in_the_users_own(paper, tmp_path, monkeypatch):
    zotero = Storage(tmp_path)
    cite(paper, "smith2020")
    fake = FakeBBT({1: {"smith2020": [zotero.file("s.pdf", PDF)]}})
    sync(paper, monkeypatch, fake)
    assert [method for method, _ in fake.calls] == ["item.attachments"]


def test_a_file_put_there_by_hand_is_never_written_over(paper, tmp_path, monkeypatch):
    zotero = Storage(tmp_path)
    cite(paper, "smith2020")
    mine = b"%PDF-1.4\nthe copy the author saved from the publisher\n"
    sources(paper).mkdir(parents=True, exist_ok=True)
    (sources(paper) / "smith2020.pdf").write_bytes(mine)
    (outcome,) = sync(paper, monkeypatch, FakeBBT({1: {"smith2020": [zotero.file("s.pdf", PDF)]}}))

    assert (sources(paper) / "smith2020.pdf").read_bytes() == mine
    assert outcome.status == copies.KEPT
    entry = record(paper)["files"]["smith2020.pdf"]
    assert (entry["from"], entry["sha256"]) == ("author", hashlib.sha256(mine).hexdigest())

    # Recorded as the author's, it is not the command's to replace when Zotero's changes.
    fake = FakeBBT({1: {"smith2020": [zotero.file("s2.pdf", PDF + b"% a newer version\n")]}})
    (again,) = sync(paper, monkeypatch, fake)
    assert again.status == copies.KEPT
    assert (sources(paper) / "smith2020.pdf").read_bytes() == mine


def test_an_authors_file_the_same_as_zoteros_is_never_claimed(paper, tmp_path, monkeypatch):
    """Round 1 of #361: an author's copy with Zotero's bytes was found unchanged and entered in
    the record as the command's, so that a later change in Zotero replaced it."""
    zotero = Storage(tmp_path)
    cite(paper, "smith2020")
    attachment = zotero.file("s.pdf", PDF)
    sources(paper).mkdir(parents=True, exist_ok=True)
    (sources(paper) / "smith2020.pdf").write_bytes(PDF)
    fake = FakeBBT({1: {"smith2020": [attachment]}})
    (first,) = sync(paper, monkeypatch, fake)
    assert first.status == copies.UNCHANGED
    assert record(paper)["files"]["smith2020.pdf"]["from"] == "author", "found, not written"

    Path(attachment["path"]).write_bytes(PDF + b"% the accepted manuscript instead\n")
    (second,) = sync(paper, monkeypatch, fake)
    assert second.status == copies.KEPT
    assert (sources(paper) / "smith2020.pdf").read_bytes() == PDF


def test_an_existing_file_that_cannot_be_read_is_said_and_left(paper, tmp_path, monkeypatch):
    zotero = Storage(tmp_path)
    cite(paper, "smith2020")
    sources(paper).mkdir(parents=True, exist_ok=True)
    (sources(paper) / "smith2020.pdf").write_bytes(b"%PDF-1.4\nthe author's\n")
    hashed = copies.digest

    def locked(path):
        if path.parent == sources(paper):
            raise PermissionError(13, "The process cannot access the file")
        return hashed(path)

    monkeypatch.setattr(copies, "digest", locked)
    (outcome,) = sync(paper, monkeypatch, FakeBBT({1: {"smith2020": [zotero.file("s.pdf", PDF)]}}))
    assert outcome.status == copies.KEPT and "could not be read" in outcome.said


def test_a_copy_it_wrote_is_replaced_when_zoteros_changes(paper, tmp_path, monkeypatch):
    zotero = Storage(tmp_path)
    cite(paper, "smith2020")
    attachment = zotero.file("s.pdf", PDF)
    fake = FakeBBT({1: {"smith2020": [attachment]}})
    sync(paper, monkeypatch, fake)
    newer = PDF + b"% with the correction the journal published\n"
    Path(attachment["path"]).write_bytes(newer)
    reset_cache()
    (outcome,) = sync(paper, monkeypatch, fake)

    assert outcome.status == copies.UPDATED
    assert (sources(paper) / "smith2020.pdf").read_bytes() == newer
    assert record(paper)["files"]["smith2020.pdf"]["sha256"] == hashlib.sha256(newer).hexdigest()


def test_a_copy_changed_since_it_was_written_is_kept(paper, tmp_path, monkeypatch):
    zotero = Storage(tmp_path)
    cite(paper, "smith2020")
    attachment = zotero.file("s.pdf", PDF)
    fake = FakeBBT({1: {"smith2020": [attachment]}})
    sync(paper, monkeypatch, fake)
    (sources(paper) / "smith2020.pdf").write_bytes(b"%PDF-1.4\nreplaced by hand\n")
    Path(attachment["path"]).write_bytes(PDF + b"% newer in Zotero\n")
    reset_cache()
    (outcome,) = sync(paper, monkeypatch, fake)

    assert outcome.status == copies.KEPT
    assert (sources(paper) / "smith2020.pdf").read_bytes() == b"%PDF-1.4\nreplaced by hand\n"


def test_a_second_run_changes_nothing(paper, tmp_path, monkeypatch):
    zotero = Storage(tmp_path)
    cite(paper, "smith2020")
    fake = FakeBBT({1: {"smith2020": [zotero.file("s.pdf", PDF)]}})
    sync(paper, monkeypatch, fake)
    before = (paper / "literature" / copies.RECORD).read_bytes()
    reset_cache()
    (outcome,) = sync(paper, monkeypatch, fake)

    assert outcome.status == copies.UNCHANGED
    assert (paper / "literature" / copies.RECORD).read_bytes() == before


def test_two_files_of_one_kind_are_refused_rather_than_one_guessed(paper, tmp_path, monkeypatch):
    zotero = Storage(tmp_path)
    cite(paper, "two2014", "twins2013")
    fake = FakeBBT(
        {
            1: {
                "two2014": [zotero.file("article.pdf", PDF), zotero.file("supp.pdf", b"%PDF s")],
                "twins2013": [zotero.file("a.pdf", PDF), zotero.file("b.pdf", PDF)],
            }
        }
    )
    found = by_key(sync(paper, monkeypatch, fake))

    assert not (sources(paper) / "two2014.pdf").exists()
    (refused,) = found["two2014"]
    assert refused.status == copies.NO_COPY and "2 .pdf files" in refused.said
    assert (sources(paper) / "twins2013.pdf").read_bytes() == PDF, "one file twice is one file"


def test_a_file_check_cannot_read_is_not_copied(paper, tmp_path, monkeypatch):
    zotero = Storage(tmp_path)
    cite(paper, "book2012")
    fake = FakeBBT({1: {"book2012": [zotero.file("b.epub", b"PK")]}})
    (outcome,) = sync(paper, monkeypatch, fake)

    assert outcome.status == copies.NO_COPY and ".epub" in outcome.said
    assert not list(sources(paper).iterdir())


def test_zoteros_text_is_taken_for_a_file_check_cannot_read(paper, tmp_path, monkeypatch):
    """Round 1 of #361: the same attachment gave its text when its file was absent and nothing
    when its file was here in a kind check cannot read."""
    zotero = Storage(tmp_path)
    cite(paper, "book2012")
    attachment = zotero.file("b.epub", b"PK")
    (Path(attachment["path"]).parent / ".zotero-ft-cache").write_text("Chapter one.", "utf-8")
    (outcome,) = sync(paper, monkeypatch, FakeBBT({1: {"book2012": [attachment]}}))

    assert outcome.status == copies.COPIED
    assert (sources(paper) / "book2012.txt").read_text("utf-8") == "Chapter one."
    # Round 2 of #361: the line said the file was not on this computer, and it was.
    assert "not on this computer" not in outcome.said and ".epub" in outcome.said


@pytest.mark.parametrize("indexed", [False, True, "absent"], ids=["alone", "text", "only text"])
@pytest.mark.parametrize("kind", [".csv", ".json", ".xml", ".bib", ".ris", ".nbib"])
def test_a_data_or_citation_file_is_not_copied_as_the_work(
    paper, tmp_path, monkeypatch, kind, indexed
):
    """Round 1 of #361: G7 reads these suffixes, and a supplementary table or a citation file
    attached in Zotero was copied as the work's text. Round 2: nor through Zotero's text of it,
    which is taken only for a file not here or an EPUB."""
    zotero = Storage(tmp_path)
    cite(paper, "data2011")
    attachment = zotero.file("table" + kind, b"a,b\n1,2\n")
    if indexed:
        (Path(attachment["path"]).parent / ".zotero-ft-cache").write_text("a b 1 2", "utf-8")
    if indexed == "absent":  # #364: nor its text where the file is not on this computer
        Path(attachment["path"]).unlink()
    (outcome,) = sync(paper, monkeypatch, FakeBBT({1: {"data2011": [attachment]}}))

    assert outcome.status == copies.NO_COPY and kind in outcome.said
    assert not list(sources(paper).iterdir())


def test_an_entry_whose_file_is_gone_is_kept_and_its_copy_taken_again(
    paper, tmp_path, monkeypatch
):
    """Basile, 2026-11-05, reversing round 2 of #361 for this case: with the copies out of
    git, a file is gone on every fresh clone, and dropping its entry emptied the record CI
    reads. The entry stays while its file is absent; the command's copy is taken again and
    its entry rewritten. A file saved by hand in its place with other bytes is still the
    author's; one with the bytes the command wrote is taken for the command's (#364)."""
    zotero = Storage(tmp_path)
    cite(paper, "smith2020")
    held: dict[str, list | None] = {"smith2020": [zotero.file("a.pdf", PDF)]}
    fake = FakeBBT({1: held})
    sync(paper, monkeypatch, fake)
    (sources(paper) / "smith2020.pdf").unlink()
    held["smith2020"] = None
    sync(paper, monkeypatch, fake)
    assert record(paper)["files"]["smith2020.pdf"]["from"] == "zotero", "the entry stays"

    newer = PDF + b"% another version\n"
    held["smith2020"] = [zotero.file("c.pdf", newer)]
    (outcome,) = sync(paper, monkeypatch, fake)
    assert outcome.status == copies.COPIED
    assert record(paper)["files"]["smith2020.pdf"]["sha256"] == hashlib.sha256(newer).hexdigest()

    (sources(paper) / "smith2020.pdf").write_bytes(b"%PDF-1.4\nthe author's own\n")
    held["smith2020"] = [zotero.file("d.pdf", PDF + b"% a third\n")]
    (outcome,) = sync(paper, monkeypatch, fake)
    assert outcome.status == copies.KEPT


def test_a_run_in_a_clone_keeps_every_entry_and_writes_no_author_s_name(
    paper, tmp_path, monkeypatch, capsys
):
    """A co-author's clone holds none of the copies: the run keeps the entries of both, takes
    the command's copy again, and does not write Zotero's copy into the name of a file an
    author saved, which it says to get from whoever saved it."""
    zotero = Storage(tmp_path)
    cite(paper, "printed2010", "smith2020")
    sources(paper).mkdir(parents=True, exist_ok=True)
    mine = b"%PDF-1.4\nthe report, saved by hand\n"
    (sources(paper) / "printed2010.pdf").write_bytes(mine)
    fake = FakeBBT({1: {"printed2010": None, "smith2020": [zotero.file("s.pdf", PDF)]}})
    sync(paper, monkeypatch, fake)
    before = record(paper)["files"]
    assert {name: entry["from"] for name, entry in before.items()} == {
        "printed2010.pdf": "author", "smith2020.pdf": "zotero"}  # fmt: skip

    for name in before:
        (sources(paper) / name).unlink()
    clone = FakeBBT({1: {"printed2010": [zotero.file("p.pdf", PDF + b"% Zotero's\n")],
                         "smith2020": [zotero.file("s2.pdf", PDF)]}})  # fmt: skip
    assert run(paper, monkeypatch, clone) == 0
    out = capsys.readouterr().out
    assert not (sources(paper) / "printed2010.pdf").exists()
    assert (sources(paper) / "smith2020.pdf").read_bytes() == PDF
    assert record(paper)["files"]["printed2010.pdf"] == before["printed2010.pdf"]
    assert "printed2010.pdf" in out and "whoever saved it" in out


@pytest.mark.parametrize("zotero_has", ["nothing", "another kind"])
def test_an_absent_authors_file_is_said_whatever_zotero_offers(
    paper, tmp_path, monkeypatch, capsys, zotero_has
):
    """The author's file, recorded and not on this computer, is said to come from whoever
    saved it when Zotero holds nothing for the work, or a file of another kind, as when it
    offers one of the same name (round 2 of #525: only that case said so). Nothing is listed
    as having no copy: git ignores the copies, so G7 notes the file rather than failing it."""
    from kept_away import a_repository

    a_repository(paper)
    zotero = Storage(tmp_path)
    cite(paper, "printed2010")
    sources(paper).mkdir(parents=True, exist_ok=True)
    (sources(paper) / "printed2010.pdf").write_bytes(b"%PDF-1.4\nthe report, saved by hand\n")
    sync(paper, monkeypatch, FakeBBT({1: {"printed2010": None}}))
    (sources(paper) / "printed2010.pdf").unlink()
    offered = None if zotero_has == "nothing" else [zotero.file("page.html", b"<p>a page</p>")]
    assert run(paper, monkeypatch, FakeBBT({1: {"printed2010": offered}})) == 0
    out = capsys.readouterr().out
    assert "literature/sources/printed2010.pdf was saved there by hand" in out
    assert "whoever saved it" in out
    assert "No copy for" not in out
    assert not (sources(paper) / "printed2010.pdf").exists()


def test_an_absent_authors_file_g7_fails_is_listed_as_having_no_copy(
    paper, monkeypatch, capsys
):
    """Where the copies are committed (`sources_in_git: true`), an absent file fails G7, so
    the work is listed as having no copy, with where its file comes from (round 1 of #534:
    it was counted as stored by hand)."""
    from kept_away import a_repository

    a_repository(paper)
    document = yaml.safe_load((paper / "paper.yaml").read_text(encoding="utf-8"))
    document["literature"] = {"sources_in_git": True}
    (paper / "paper.yaml").write_text(yaml.safe_dump(document, sort_keys=False), "utf-8")
    cite(paper, "printed2010")
    sources(paper).mkdir(parents=True, exist_ok=True)
    (sources(paper) / "printed2010.pdf").write_bytes(PDF)
    sync(paper, monkeypatch, FakeBBT({1: {"printed2010": None}}))
    (sources(paper) / "printed2010.pdf").unlink()
    assert run(paper, monkeypatch, FakeBBT({1: {"printed2010": None}})) == 0
    out = capsys.readouterr().out
    assert "No copy for 1 cited work" in out, out
    assert "printed2010.pdf was saved there by hand" in out and "whoever saved it" in out


def test_the_record_says_which_files_are_the_authors(paper, monkeypatch):
    cite(paper, "printed2010")
    sources(paper).mkdir(parents=True, exist_ok=True)
    (sources(paper) / "printed2010.txt").write_bytes(b"Read from the printed report.")
    sync(paper, monkeypatch, FakeBBT({1: {"printed2010": None}}))
    header = (paper / "literature" / copies.RECORD).read_text("utf-8").split("schema:")[0]
    assert "from: author" in header and "never replaced" in header


def test_the_record_is_written_as_the_third_version_and_the_first_is_read(paper, monkeypatch):
    cite(paper, "printed2010")
    sources(paper).mkdir(parents=True, exist_ok=True)
    (sources(paper) / "printed2010.txt").write_bytes(b"Read from the printed report.")
    files = {"other.txt": {"key": "other2020", "sha256": "0" * 64, "bytes": 1,
                           "from": "zotero", "copied": "2026-10-20"}}  # fmt: skip
    (paper / "literature" / copies.RECORD).write_text(
        yaml.safe_dump({"schema": "manuscript-guard/sources/1", "files": files}), "utf-8")
    sync(paper, monkeypatch, FakeBBT({1: {"printed2010": None}}))
    written = record(paper)
    assert written["schema"] == "manuscript-guard/sources/3"
    assert set(written["files"]) == {"other.txt", "printed2010.txt"}


def test_the_authors_files_of_a_second_version_record_stay_theirs(paper, tmp_path, monkeypatch):
    """The second version is the first to hold the author's own files. One that is here and
    as recorded is left as it was entered; one that is not here, as on a fresh clone, is said
    to come from whoever saved it, and Zotero's copy is not put in its name."""
    zotero = Storage(tmp_path)
    cite(paper, "printed2010", "smith2020")
    sources(paper).mkdir(parents=True, exist_ok=True)
    text = b"Read from the printed report."
    (sources(paper) / "printed2010.txt").write_bytes(text)
    files = {
        "printed2010.txt": {"key": "printed2010", "sha256": hashlib.sha256(text).hexdigest(),
                            "bytes": len(text), "from": "author", "copied": "2026-10-21"},
        "smith2020.pdf": {"key": "smith2020", "sha256": "1" * 64, "bytes": 9, "from": "author",
                          "copied": "2026-10-21"},
    }  # fmt: skip
    (paper / "literature" / copies.RECORD).write_text(
        yaml.safe_dump({"schema": "manuscript-guard/sources/2", "files": files}), "utf-8")
    fake = FakeBBT({1: {"printed2010": None, "smith2020": [zotero.file("s.pdf", PDF)]}})
    found = by_key(sync(paper, monkeypatch, fake))
    assert record(paper) == {"schema": "manuscript-guard/sources/2", "files": files}, (
        "a record nothing changed is left as it was")
    assert not (sources(paper) / "smith2020.pdf").exists()
    assert any("smith2020.pdf was saved there by hand" in one.said for one in found["smith2020"])


def test_a_record_of_a_newer_version_is_not_to_be_deleted(paper, capsys, monkeypatch):
    cite(paper, "smith2020")
    (paper / "literature" / copies.RECORD).write_text(
        yaml.safe_dump({"schema": "manuscript-guard/sources/9", "files": {}}), "utf-8")
    assert run(paper, monkeypatch, FakeBBT({1: {}})) == 2
    err = capsys.readouterr().err
    assert "newer" in err and "delete it" not in err


def test_a_dry_run_writes_nothing(paper, tmp_path, monkeypatch, capsys):
    zotero = Storage(tmp_path)
    cite(paper, "smith2020")
    fake = FakeBBT({1: {"smith2020": [zotero.file("s.pdf", PDF)]}})
    assert run(paper, monkeypatch, fake, "--dry-run") == 0

    assert not list(sources(paper).iterdir())
    assert not (paper / "literature" / copies.RECORD).exists()
    assert "would copy" in capsys.readouterr().out


def test_a_work_stored_by_hand_is_not_listed_as_having_no_copy(paper, monkeypatch, capsys):
    cite(paper, "printed2010")
    sources(paper).mkdir(parents=True, exist_ok=True)
    (sources(paper) / "printed2010.txt").write_text("Read from the printed report.", "utf-8")
    assert run(paper, monkeypatch, FakeBBT({1: {"printed2010": None}})) == 0

    out = capsys.readouterr().out
    assert "No copy for" not in out
    assert "@printed2010" in out and "printed2010.txt" in out


def test_a_key_with_a_colon_is_filed_under_the_name_the_gate_reads(paper, tmp_path, monkeypatch):
    zotero = Storage(tmp_path)
    cite(paper, "smith:2020")
    sync(paper, monkeypatch, FakeBBT({1: {"smith:2020": [zotero.file("s.pdf", PDF)]}}))
    assert (sources(paper) / "smith_2020.pdf").read_bytes() == PDF
    assert record(paper)["files"]["smith_2020.pdf"]["key"] == "smith:2020"


def test_nothing_cited_exits_2_and_asks_zotero_nothing(paper, monkeypatch, capsys):
    fake = FakeBBT({1: {}})
    assert run(paper, monkeypatch, fake) == 2
    assert fake.calls == []
    assert "cites nothing" in capsys.readouterr().err


def test_a_zotero_that_does_not_answer_exits_2_and_writes_nothing(paper, monkeypatch, capsys):
    cite(paper, "smith2020")

    def down(method, params, timeout=20):
        raise ZoteroUnavailable("could not reach Better BibTeX. Is Zotero running?")

    assert run(paper, monkeypatch, down) == 2
    assert "Is Zotero running?" in capsys.readouterr().err
    assert not list(sources(paper).iterdir())


def test_what_was_copied_before_zotero_stopped_is_recorded(paper, tmp_path, monkeypatch, capsys):
    zotero = Storage(tmp_path)
    cite(paper, "first2020", "second2019")
    answered = FakeBBT({1: {"first2020": [zotero.file("f.pdf", PDF)]}})

    def stops(method, params, timeout=20):
        if params[0] == "second2019":
            raise ZoteroUnavailable("Better BibTeX did not answer item.attachments within 300 s")
        return answered(method, params, timeout)

    assert run(paper, monkeypatch, stops) == 2
    assert (sources(paper) / "first2020.pdf").read_bytes() == PDF
    assert set(record(paper)["files"]) == {"first2020.pdf"}, "a later run may replace it"


def test_a_file_that_cannot_be_written_is_said_and_left(paper, tmp_path, monkeypatch):
    """Windows refuses to replace a PDF a viewer holds open."""
    zotero = Storage(tmp_path)
    cite(paper, "open2020")

    def held_open(source, target):
        raise PermissionError(13, "The process cannot access the file")

    monkeypatch.setattr(copies.os, "replace", held_open)
    (outcome,) = sync(paper, monkeypatch, FakeBBT({1: {"open2020": [zotero.file("o.pdf", PDF)]}}))

    assert outcome.status == copies.KEPT and "could not be written" in outcome.said
    assert not list(sources(paper).iterdir()), "nothing left behind, half-written or whole"
    assert not (paper / "literature" / copies.RECORD).exists()


def test_a_record_that_is_not_one_stops_the_command(paper, tmp_path, monkeypatch, capsys):
    zotero = Storage(tmp_path)
    cite(paper, "smith2020")
    (paper / "literature" / copies.RECORD).write_text("files: [not, a, mapping]\n", "utf-8")
    fake = FakeBBT({1: {"smith2020": [zotero.file("s.pdf", PDF)]}})
    assert run(paper, monkeypatch, fake) == 2

    assert copies.RECORD in capsys.readouterr().err
    assert not list(sources(paper).iterdir())


def test_better_bibtexs_not_found_is_told_apart_from_other_refusals(monkeypatch):
    """At the wire: the error object rides on the exception, so "not found" moves on to the
    group libraries and an unknown method is raised."""
    answers = {
        "item.attachments": {"code": -32602, "message": "nobody2000 not found"},
        "user.groups": None,
    }

    class Reply(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def urlopen(request, timeout):
        method = json.loads(request.data)["method"]
        if answers[method] is None:
            return Reply(json.dumps({"result": [{"id": 1, "name": "My Library"}]}).encode())
        return Reply(json.dumps({"error": answers[method]}).encode())

    monkeypatch.delenv(client.NO_ZOTERO, raising=False)  # the transport is a fake
    monkeypatch.setattr(client.urllib.request, "urlopen", urlopen)
    assert client.attachments("nobody2000") is None

    answers["item.attachments"] = {"code": -32601, "message": "method not found"}
    reset_cache()
    with pytest.raises(ZoteroRefused):
        client.attachments("nobody2000")


# ------------------------------------------------- `--from`: a folder of PDFs named by DOI
#
# The names are written out here as auto-paper-harvester gives them (commit 4bcb9b5), not
# made by the function under test: `clients._safe_identifier` for an open copy or a
# publisher's service, `browser_fallback._doi_to_pdf_path` and `real_browser._slug` for its
# two browser passes.

SICI = "10.1002/(SICI)1097-4636(199706)35:4<417::AID-JBM3>3.0.CO;2-H"
#: `_safe_identifier`: each run made one `_`, case kept.
SICI_SERVICE = "10.1002_SICI_1097-4636_199706_35_4_417_AID-JBM3_3.0.CO_2-H"
#: `_doi_to_pdf_path`: in lower case, each run made one `_`.
SICI_PLAYWRIGHT = "10.1002_sici_1097-4636_199706_35_4_417_aid-jbm3_3.0.co_2-h"
#: `_slug`: in lower case, each character made `_`.
SICI_CHROME = "10.1002__sici_1097-4636_199706_35_4_417__aid-jbm3_3.0.co_2-h"
LONG = "10.1000/" + "a" * 160
#: `_safe_identifier` cuts a name at 150 characters; the browser passes do not.
LONG_SERVICE = ("10.1000_" + "a" * 160)[:150]


def bib(root: Path, **dois: str | None) -> None:
    """Write `references.bib` with an article for each key, with the DOI given, or none."""
    entries = []
    for key, doi in dois.items():
        field = f"  doi = {{{doi}}},\n" if doi is not None else ""
        entries.append(f"@article{{{key},\n  title = {{A study}},\n{field}  year = {{2020}},\n}}\n")
    (root / "literature" / "references.bib").write_text("\n".join(entries), "utf-8")


def put(folder: Path, name: str, data: bytes = PDF) -> Path:
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def harvest(root: Path, folder: Path, *extra: str) -> int:
    return main(["sync-sources", str(root), "--from", str(folder), *extra])


def test_a_downloaded_pdf_is_filed_under_the_key_of_its_doi(paper, tmp_path, monkeypatch, capsys):
    cite(paper, "smith2020")
    bib(paper, smith2020="https://doi.org/10.1016/J.Cell.2020.01.001")
    papers = tmp_path / "papers"
    put(papers, "10.1016_J.Cell.2020.01.001/10.1016_J.Cell.2020.01.001.pdf")
    put(papers, "10.1016_J.Cell.2020.01.001/supplementary_1.pdf", b"%PDF-1.4\ntable S1\n")
    fake = FakeBBT({1: {}})
    monkeypatch.setattr(client, "rpc", fake)
    assert harvest(paper, papers) == 0

    assert (sources(paper) / "smith2020.pdf").read_bytes() == PDF
    assert record(paper)["files"]["smith2020.pdf"] == {
        "key": "smith2020",
        "sha256": hashlib.sha256(PDF).hexdigest(),
        "bytes": len(PDF),
        "from": "folder",
        "doi": "10.1016/j.cell.2020.01.001",
        "copied": date.today().isoformat(),
    }
    text = (paper / "literature" / copies.RECORD).read_text("utf-8")
    assert str(tmp_path) not in text and "papers" not in text, "no path on this computer"
    out = capsys.readouterr().out
    assert "copied literature/sources/smith2020.pdf (from the folder" in out
    assert "named for no DOI" not in out, "a supplement in the DOI's folder is not counted"
    assert fake.calls == [], "Zotero is not asked"


@pytest.mark.parametrize(
    "name",
    [
        f"{SICI_SERVICE}/{SICI_SERVICE}.pdf",
        f"_browser_fallback/{SICI_PLAYWRIGHT}.pdf",
        f"_browser_fallback/{SICI_CHROME}.pdf",
        f"{SICI_PLAYWRIGHT}.pdf",
        f"{SICI_CHROME}.PDF",
        f"{SICI_SERVICE}/article.pdf",
    ],
    ids=["service", "playwright", "chrome", "flat", "flat-upper-suffix", "older-harvester"],
)
def test_each_name_and_place_a_downloader_gives_a_doi_is_read(paper, tmp_path, name):
    cite(paper, "sici1997")
    bib(paper, sici1997=SICI.lower())
    put(tmp_path / "papers", name)
    assert harvest(paper, tmp_path / "papers") == 0
    assert (sources(paper) / "sici1997.pdf").read_bytes() == PDF


@pytest.mark.parametrize(
    ("doi", "name"),
    [
        ("10.1000/xyz(1)", "10.1000_xyz_1/10.1000_xyz_1.pdf"),
        ("10.1000/xyz(1)", "_browser_fallback/10.1000_xyz_1.pdf"),
        ("10.1000/xyz(1)", "_browser_fallback/10.1000_xyz_1_.pdf"),
        (LONG, f"{LONG_SERVICE}/{LONG_SERVICE}.pdf"),
        (LONG, f"_browser_fallback/{'10.1000_' + 'a' * 160}.pdf"),
        # A DOI `references.bib` writes with a TeX escape: the PDF is named for the DOI.
        ("10.1000/abc" + chr(92) + "_def", "10.1000_abc_def/10.1000_abc_def.pdf"),
    ],
    ids=["service-ends-stripped", "playwright-ends-stripped", "chrome-ends-kept",
         "service-cut-at-150", "browser-not-cut", "tex-escaped"],
)  # fmt: skip
def test_a_doi_whose_name_is_cut_or_trimmed_is_still_found(paper, tmp_path, doi, name):
    cite(paper, "edge2020")
    bib(paper, edge2020=doi)
    put(tmp_path / "papers", name)
    assert harvest(paper, tmp_path / "papers") == 0
    assert (sources(paper) / "edge2020.pdf").read_bytes() == PDF


def test_a_page_saved_as_a_pdf_is_refused_and_said(paper, tmp_path, capsys):
    cite(paper, "paywall2021", "beside2021")
    bib(paper, paywall2021="10.1000/paywall", beside2021="10.1000/beside")
    page = b"<!DOCTYPE html><html><body>Sign in through your institution</body></html>"
    put(tmp_path / "papers", "10.1000_paywall/10.1000_paywall.pdf", page)
    put(tmp_path / "papers", "_browser_fallback/10.1000_beside.pdf", page)
    put(tmp_path / "papers", "10.1000_beside/10.1000_beside.pdf")
    assert harvest(paper, tmp_path / "papers") == 0

    assert not (sources(paper) / "paywall2021.pdf").exists()
    assert (sources(paper) / "beside2021.pdf").read_bytes() == PDF, "the real PDF is taken"
    listed = capsys.readouterr().out.split("No copy for 1 cited work:")[1]
    assert "@paywall2021" in listed and "does not begin with %PDF-" in listed
    assert "10.1000_paywall/10.1000_paywall.pdf" in listed
    assert set(record(paper)["files"]) == {"beside2021.pdf"}


def test_from_reads_a_name_and_a_pdf_s_first_bytes_and_nothing_more(paper, tmp_path, capsys):
    """A known gap (DESIGN.md, Known gaps, "`sync-sources --from` matches only a name a DOI
    spells, at the places the harvester puts it"): a PDF named by its PMID or its citation
    key is counted as named for no cited DOI and not copied; a PDF with bytes before its
    `%PDF-` is refused; and any file that begins with it, the wrong paper, is copied."""
    cite(paper, "smith2020", "late2021", "wrong2019", "pubmed2018")
    bib(paper, smith2020="10.1000/smith", late2021="10.1000/late", wrong2019="10.1000/wrong",
        pubmed2018="10.1000/pubmed")  # fmt: skip
    bibfile = paper / "literature" / "references.bib"
    text = bibfile.read_text("utf-8")
    bibfile.write_text(text.replace("@article{pubmed2018,\n", "@article{pubmed2018,\n"
                                    "  pmid = {31000001},\n"), "utf-8")  # fmt: skip
    assert "pmid = {31000001}" in bibfile.read_text("utf-8")
    papers = tmp_path / "papers"
    put(papers, "31000001.pdf")
    put(papers, "smith2020.pdf")
    put(papers, "10.1000_late.pdf", b"\r\n" + PDF)
    another = b"%PDF-1.4\nanother paper entirely, cut short"
    put(papers, "10.1000_wrong.pdf", another)
    assert harvest(paper, papers) == 0

    out = capsys.readouterr().out
    assert "2 PDFs in the folder are named for no DOI the manuscript cites" in out
    assert not (sources(paper) / "smith2020.pdf").exists()
    assert not (sources(paper) / "pubmed2018.pdf").exists(), "its PMID names the file"
    assert not (sources(paper) / "late2021.pdf").exists()
    listed = out.split("No copy for 3 cited works:")[1]
    assert "@late2021" in listed and "does not begin with %PDF-" in listed
    assert "@pubmed2018: the folder has no PDF named for its DOI, 10.1000/pubmed" in listed
    assert (sources(paper) / "wrong2019.pdf").read_bytes() == another


def test_a_file_both_sources_hold_and_a_name_two_dois_spell_are_read_by_the_record(
    paper, tmp_path, monkeypatch
):
    """A known gap (DESIGN.md, Known gaps, "`sync-sources --from` matches only a name a DOI
    spells, at the places the harvester puts it"): a file Zotero copied that the folder
    holds in the same bytes stays recorded as Zotero's; and a name is weighed against the
    cited DOIs alone, so the PDF of an uncited `10.1000/a;b` is taken for a cited
    `10.1000/a:b`."""
    zotero = Storage(tmp_path)
    cite(paper, "zot2020", "colon2020")
    bib(paper, zot2020="10.1000/zot", colon2020="10.1000/a:b")
    papers = tmp_path / "papers"
    put(papers, "10.1000_zot.pdf")
    semicolon = b"%PDF-1.4\nthe uncited 10.1000/a;b\n"
    put(papers, "10.1000_a_b.pdf", semicolon)
    sync(paper, monkeypatch, FakeBBT({1: {"zot2020": [zotero.file("z.pdf", PDF)],
                                          "colon2020": None}}))  # fmt: skip
    project = load_project(paper)[0]
    found = by_key(copies.sync(project, offered=downloads.offer(project, papers)))

    (same,) = found["zot2020"]
    assert same.status == copies.UNCHANGED, same.said
    assert record(paper)["files"]["zot2020.pdf"]["from"] == "zotero"
    assert (sources(paper) / "colon2020.pdf").read_bytes() == semicolon
    assert record(paper)["files"]["colon2020.pdf"]["doi"] == "10.1000/a:b"


def test_a_file_the_folder_copied_first_stays_the_folder_s_when_zotero_holds_it_too(
    paper, tmp_path, monkeypatch
):
    """A known gap (DESIGN.md, Known gaps, "`sync-sources --from` matches only a name a DOI
    spells, at the places the harvester puts it"), the other order: a file copied from the
    folder that Zotero then gives in the same bytes stays recorded as the folder's."""
    zotero = Storage(tmp_path)
    cite(paper, "fold2019")
    bib(paper, fold2019="10.1000/fold")
    put(tmp_path / "papers", "10.1000_fold.pdf")
    assert harvest(paper, tmp_path / "papers") == 0
    assert record(paper)["files"]["fold2019.pdf"]["from"] == "folder"

    (same,) = sync(paper, monkeypatch, FakeBBT({1: {"fold2019": [zotero.file("f.pdf", PDF)]}}))
    assert same.status == copies.UNCHANGED, same.said
    assert record(paper)["files"]["fold2019.pdf"]["from"] == "folder"


def test_two_pdfs_of_one_doi_that_differ_are_neither_copied(paper, tmp_path):
    cite(paper, "twice2019", "same2018")
    bib(paper, twice2019="10.1000/twice", same2018="10.1000/same")
    papers = tmp_path / "papers"
    put(papers, "10.1000_twice/10.1000_twice.pdf")
    put(papers, "_browser_fallback/10.1000_twice.pdf", PDF + b"% stamped at download\n")
    put(papers, "10.1000_same/10.1000_same.pdf")
    put(papers, "_browser_fallback/10.1000_same.pdf")
    project = load_project(paper)[0]
    found = by_key(copies.sync(project, offered=downloads.offer(project, papers)))

    (refused,) = found["twice2019"]
    assert refused.status == copies.NO_COPY and "2 PDFs of its DOI that differ" in refused.said
    assert not (sources(paper) / "twice2019.pdf").exists()
    assert (sources(paper) / "same2018.pdf").read_bytes() == PDF, "one file twice is one file"


def test_a_name_two_cited_dois_spell_is_copied_for_neither(paper, tmp_path):
    cite(paper, "colon2020", "semicolon2020")
    bib(paper, colon2020="10.1000/a:b", semicolon2020="10.1000/a;b")
    put(tmp_path / "papers", "10.1000_a_b.pdf")
    project = load_project(paper)[0]
    found = by_key(copies.sync(project, offered=downloads.offer(project, tmp_path / "papers")))

    for key in ("colon2020", "semicolon2020"):
        (outcome,) = found[key]
        assert outcome.status == copies.NO_COPY and "10.1000/a:b, 10.1000/a;b" in outcome.said
    assert not list(sources(paper).iterdir())


@pytest.mark.parametrize("differs", [True, False], ids=["differs", "same-bytes"])
def test_a_file_two_cited_dois_could_be_of_is_weighed_against_one_of_their_own(
    paper, tmp_path, differs
):
    """`10.1000/a(b)` alone is `10.1000_a_b_` through Chrome; both it and `10.1000/a_b` are
    `10.1000_a_b` otherwise (round 1: the shared file was passed over without a word)."""
    cite(paper, "paren2020", "under2020")
    bib(paper, paren2020="10.1000/a(b)", under2020="10.1000/a_b")
    put(tmp_path / "papers", "_browser_fallback/10.1000_a_b_.pdf")
    put(tmp_path / "papers", "10.1000_a_b.pdf", PDF + b"% another download\n" if differs else PDF)
    project = load_project(paper)[0]
    found = by_key(copies.sync(project, offered=downloads.offer(project, tmp_path / "papers")))

    (paren,) = found["paren2020"]
    if differs:
        assert paren.status == copies.NO_COPY and "could be the PDF of any of" in paren.said
        assert not (sources(paper) / "paren2020.pdf").exists()
    else:
        assert (sources(paper) / "paren2020.pdf").read_bytes() == PDF
    (under,) = found["under2020"]
    assert under.status == copies.NO_COPY, "a shared file is never taken alone"
    assert not (sources(paper) / "under2020.pdf").exists()


def test_a_folder_in_the_folder_that_cannot_be_read_is_passed_over_and_said(
    paper, tmp_path, monkeypatch, capsys
):
    """A download still holding its folder stopped the whole run (round 1), and the work whose
    folder it was was said to have no PDF (round 2)."""
    cite(paper, "smith2020", "locked2020")
    bib(paper, smith2020="10.1000/smith", locked2020="10.1000/locked")
    put(tmp_path / "papers", "10.1000_smith.pdf")
    locked = tmp_path / "papers" / "10.1000_locked"
    locked.mkdir()
    listed = Path.iterdir

    def iterdir(self):
        if self == locked:
            raise PermissionError(13, "Permission denied")
        return listed(self)

    monkeypatch.setattr(Path, "iterdir", iterdir)
    assert harvest(paper, tmp_path / "papers") == 0

    assert (sources(paper) / "smith2020.pdf").read_bytes() == PDF
    out = capsys.readouterr().out
    assert "The folder's 10.1000_locked/ could not be read (Permission denied): no PDF" in out
    listed = out.split("No copy for 1 cited work:")[1]
    assert "@locked2020: the folder's 10.1000_locked/ could not be read" in listed
    assert "no PDF named for its DOI" not in listed


def test_a_doi_with_digits_of_another_script_is_recorded(paper, tmp_path):
    """G7 reads any Unicode digit as one in a DOI, and the record's schema took only 0-9, so
    the copy was written and its record refused (round 1)."""
    wide = "".join(chr(0xFF10 + int(digit)) for digit in "1234")
    cite(paper, "wide2020")
    bib(paper, wide2020=f"10.{wide}/x")
    put(tmp_path / "papers", "10._x.pdf")
    assert harvest(paper, tmp_path / "papers") == 0
    assert record(paper)["files"]["wide2020.pdf"]["doi"] == f"10.{wide}/x"


def test_one_doi_cited_under_two_keys_is_copied_for_each(paper, tmp_path):
    cite(paper, "first2020", "again2020")
    bib(paper, first2020="10.1000/one", again2020="doi:10.1000/ONE")
    put(tmp_path / "papers", "10.1000_one.pdf")
    assert harvest(paper, tmp_path / "papers") == 0
    assert (sources(paper) / "first2020.pdf").read_bytes() == PDF
    assert (sources(paper) / "again2020.pdf").read_bytes() == PDF


def test_the_folder_never_writes_over_a_file_put_there_by_hand(paper, tmp_path):
    cite(paper, "smith2020")
    bib(paper, smith2020="10.1000/smith")
    mine = b"%PDF-1.4\nthe copy the author saved from the publisher\n"
    put(sources(paper), "smith2020.pdf", mine)
    put(tmp_path / "papers", "10.1000_smith.pdf")
    project = load_project(paper)[0]
    (outcome,) = copies.sync(project, offered=downloads.offer(project, tmp_path / "papers"))

    assert outcome.status == copies.KEPT and "not the file the folder holds" in outcome.said
    assert (sources(paper) / "smith2020.pdf").read_bytes() == mine
    assert record(paper)["files"]["smith2020.pdf"]["from"] == "author"


def test_a_copy_from_the_folder_is_replaced_until_it_is_changed_by_hand(paper, tmp_path):
    cite(paper, "smith2020")
    bib(paper, smith2020="10.1000/smith")
    downloaded = put(tmp_path / "papers", "10.1000_smith.pdf")
    project = load_project(paper)[0]

    def again() -> copies.Outcome:
        (outcome,) = copies.sync(project, offered=downloads.offer(project, tmp_path / "papers"))
        return outcome

    assert again().status == copies.COPIED
    newer = PDF + b"% the corrected version\n"
    downloaded.write_bytes(newer)
    assert again().status == copies.UPDATED
    assert (sources(paper) / "smith2020.pdf").read_bytes() == newer
    (sources(paper) / "smith2020.pdf").write_bytes(b"%PDF-1.4\nannotated by hand\n")
    downloaded.write_bytes(PDF + b"% newer still\n")
    assert again().status == copies.KEPT
    assert (sources(paper) / "smith2020.pdf").read_bytes() == b"%PDF-1.4\nannotated by hand\n"


def test_neither_source_replaces_what_the_other_copied(paper, tmp_path, monkeypatch):
    """One paper downloaded twice differs in its bytes; each run would put its own back."""
    zotero = Storage(tmp_path)
    cite(paper, "zot2020", "fold2019")
    bib(paper, zot2020="10.1000/zot", fold2019="10.1000/fold")
    folder_pdf = PDF + b"% as the publisher stamped it for the harvester\n"
    put(tmp_path / "papers", "10.1000_zot.pdf", folder_pdf)
    put(tmp_path / "papers", "10.1000_fold.pdf", folder_pdf)
    fake = FakeBBT({1: {"zot2020": [zotero.file("z.pdf", PDF)], "fold2019": None}})
    sync(paper, monkeypatch, fake)
    project = load_project(paper)[0]
    found = by_key(copies.sync(project, offered=downloads.offer(project, tmp_path / "papers")))

    (kept,) = found["zot2020"]
    assert kept.status == copies.KEPT and "was copied from Zotero" in kept.said
    assert (sources(paper) / "zot2020.pdf").read_bytes() == PDF
    assert (sources(paper) / "fold2019.pdf").read_bytes() == folder_pdf
    assert record(paper)["files"]["zot2020.pdf"]["from"] == "zotero"

    reset_cache()
    fake.held[1]["fold2019"] = [zotero.file("f.pdf", PDF)]
    (back,) = by_key(sync(paper, monkeypatch, fake))["fold2019"]
    assert back.status == copies.KEPT and "was copied from the folder" in back.said
    assert (sources(paper) / "fold2019.pdf").read_bytes() == folder_pdf
    assert record(paper)["files"]["fold2019.pdf"]["from"] == "folder"


def test_a_dry_run_from_a_folder_writes_nothing(paper, tmp_path, capsys):
    cite(paper, "smith2020")
    bib(paper, smith2020="10.1000/smith")
    put(tmp_path / "papers", "10.1000_smith.pdf")
    assert harvest(paper, tmp_path / "papers", "--dry-run") == 0

    assert not list(sources(paper).iterdir())
    assert not (paper / "literature" / copies.RECORD).exists()
    assert "would copy literature/sources/smith2020.pdf" in capsys.readouterr().out


def test_the_works_the_folder_has_nothing_for_are_listed(paper, tmp_path, capsys):
    cite(paper, "has2020", "none2019", "nodoi2018", "bad2017", "absent2016")
    bib(paper, has2020="10.1000/has", none2019="10.1000/none", nodoi2018=None,
        bad2017="10.12/short")  # fmt: skip
    papers = tmp_path / "papers"
    put(papers, "10.1000_has.pdf")
    put(papers, "10.1000_uncited.pdf")
    put(papers, "Smith et al. - 2020 - A cohort.pdf")
    put(papers, "notes.txt", b"what to fetch next")
    assert harvest(paper, papers) == 0

    out = capsys.readouterr().out
    assert "2 PDFs in the folder are named for no DOI the manuscript cites" in out
    listed = out.split("No copy for 4 cited works:")[1]
    for key, why in (
        ("none2019", "no PDF named for its DOI, 10.1000/none"),
        ("nodoi2018", "no DOI in references.bib"),
        ("bad2017", "malformed"),
        ("absent2016", "not in references.bib"),
    ):
        assert f"@{key}: {why}" in listed or (f"@{key}" in listed and why in listed), (key, out)
    assert "as auto-paper-harvester does" in listed and "Zotero" not in listed


def test_a_folder_with_no_pdf_where_a_doi_names_one_says_so(paper, tmp_path, capsys):
    cite(paper, "smith2020")
    bib(paper, smith2020="10.1000/smith")
    put(tmp_path / "papers", "deeper/still/10.1000_smith.pdf")
    assert harvest(paper, tmp_path / "papers") == 0
    assert "The folder holds no PDF where a DOI names one" in capsys.readouterr().out


def test_a_folder_that_is_not_one_exits_2_and_writes_nothing(paper, tmp_path, capsys):
    cite(paper, "smith2020")
    bib(paper, smith2020="10.1000/smith")
    assert harvest(paper, tmp_path / "nowhere") == 2
    assert "is not a folder" in capsys.readouterr().err
    assert not list(sources(paper).iterdir())


@pytest.mark.parametrize(
    "entry",
    [
        {"from": "folder"},
        {"from": "folder", "doi": "10.1000/x", "attachment": "ABCD1234"},
        {"from": "zotero", "doi": "10.1000/x"},
    ],
    ids=["folder-without-its-doi", "folder-with-an-attachment", "zotero-with-a-doi"],
)
def test_a_record_entry_holds_what_its_source_gives(paper, entry):
    files = {"smith2020.pdf": {"key": "smith2020", "sha256": "0" * 64, "bytes": 1,
                               "copied": "2026-10-20", **entry}}  # fmt: skip
    (paper / "literature" / copies.RECORD).write_text(
        yaml.safe_dump({"schema": copies.SCHEMA, "files": files}), "utf-8"
    )
    with pytest.raises(ContractError):
        copies.read_record(load_project(paper)[0])


# ------------------------------------------------- the author's own files are recorded too
# The folder is kept out of git in a new project (Basile, 2026-10-20, confirmed 2026-11-05),
# and `literature/sources.yaml` is what CI has of it: a file saved by hand is entered there
# as the author's, so that G7 can tell a copy that is on another computer from one that was
# never stored, and is never replaced.


def test_a_work_saved_by_hand_is_recorded_as_the_authors(paper, monkeypatch):
    cite(paper, "printed2010")
    sources(paper).mkdir(parents=True, exist_ok=True)
    text = b"Read from the printed report."
    (sources(paper) / "printed2010.txt").write_bytes(text)
    sync(paper, monkeypatch, FakeBBT({1: {"printed2010": None}}))

    assert record(paper)["files"] == {"printed2010.txt": {
        "key": "printed2010", "sha256": hashlib.sha256(text).hexdigest(), "bytes": len(text),
        "from": "author", "copied": "2026-10-20"}}  # fmt: skip


def test_an_authors_file_changed_since_is_recorded_as_it_is_now(paper, monkeypatch):
    cite(paper, "printed2010")
    sources(paper).mkdir(parents=True, exist_ok=True)
    (sources(paper) / "printed2010.txt").write_bytes(b"The first reading.")
    fake = FakeBBT({1: {"printed2010": None}})
    sync(paper, monkeypatch, fake)
    (sources(paper) / "printed2010.txt").write_bytes(b"The page read again, in full.")
    sync(paper, monkeypatch, fake)

    entry = record(paper)["files"]["printed2010.txt"]
    assert entry["sha256"] == hashlib.sha256(b"The page read again, in full.").hexdigest()
    assert (entry["from"], entry["bytes"]) == ("author", 29)


def test_a_file_the_ledger_names_under_another_name_is_recorded_for_its_work(paper, monkeypatch):
    cite(paper, "printed2010")
    sources(paper).mkdir(parents=True, exist_ok=True)
    (sources(paper) / "annual-report.txt").write_bytes(b"The rate was 14 per 1000.")
    (paper / "literature" / "ledger.yaml").write_text(yaml.safe_dump({
        "schema": "manuscript-guard/ledger/1", "entries": [{
            "key": "background.rate", "value": 14, "citekey": "printed2010",
            "depth": "full-text", "source_file": "sources/annual-report.txt",
            "locator": "p. 3", "quote": "The rate was 14 per 1000."}]}), "utf-8")  # fmt: skip
    sync(paper, monkeypatch, FakeBBT({1: {"printed2010": None}}))

    entry = record(paper)["files"]["annual-report.txt"]
    assert (entry["key"], entry["from"]) == ("printed2010", "author")


def test_the_authors_files_are_recorded_when_zotero_does_not_answer(paper, monkeypatch, capsys):
    cite(paper, "printed2010")
    sources(paper).mkdir(parents=True, exist_ok=True)
    (sources(paper) / "printed2010.txt").write_bytes(b"Read from the printed report.")

    def down(method, params, timeout=20):
        raise ZoteroUnavailable("could not reach Better BibTeX. Is Zotero running?")

    assert run(paper, monkeypatch, down) == 2
    assert record(paper)["files"]["printed2010.txt"]["from"] == "author"


def test_a_dry_run_records_no_file_of_the_authors(paper, monkeypatch):
    cite(paper, "printed2010")
    sources(paper).mkdir(parents=True, exist_ok=True)
    (sources(paper) / "printed2010.txt").write_bytes(b"Read from the printed report.")
    sync(paper, monkeypatch, FakeBBT({1: {"printed2010": None}}), dry_run=True)
    assert not (paper / "literature" / copies.RECORD).exists()


@pytest.mark.parametrize("extra", [{"attachment": "ABCD1234"}, {"doi": "10.1000/x"}],
                         ids=["with-an-attachment", "with-a-doi"])  # fmt: skip
def test_an_authors_entry_names_no_attachment_and_no_doi(paper, extra):
    files = {"smith2020.pdf": {"key": "smith2020", "sha256": "0" * 64, "bytes": 1,
                               "copied": "2026-10-20", "from": "author", **extra}}  # fmt: skip
    (paper / "literature" / copies.RECORD).write_text(
        yaml.safe_dump({"schema": copies.SCHEMA, "files": files}), "utf-8"
    )
    with pytest.raises(ContractError):
        copies.read_record(load_project(paper)[0])


def test_a_ledger_that_cannot_be_read_stops_no_copy(paper, monkeypatch):
    cite(paper, "printed2010")
    sources(paper).mkdir(parents=True, exist_ok=True)
    (sources(paper) / "printed2010.txt").write_bytes(b"Read from the printed report.")
    (paper / "literature" / "ledger.yaml").write_text("entries: [unclosed", "utf-8")
    sync(paper, monkeypatch, FakeBBT({1: {"printed2010": None}}))
    assert record(paper)["files"]["printed2010.txt"]["from"] == "author"


# ------------------------------------------------- a second item of the work, by its DOI (#806)

DOI = "10.1000/ABC.1"


def item(key: str, *, doi: str = "https://doi.org/10.1000/abc.1", library: str = "My Library",
         title: str = "A title"):  # fmt: skip
    return {"citation-key": key, "DOI": doi, "library": library, "title": title}


def with_doi(root: Path, key: str, doi: str = DOI) -> None:
    entry = f"@article{{{key},\n  title = {{A title}},\n  doi = {{{doi}}},\n}}\n"
    (root / "literature" / "references.bib").write_text(entry, "utf-8")


def test_the_pdf_of_the_second_item_the_connector_made_is_copied_and_both_are_named(
    paper, tmp_path, monkeypatch, capsys
):
    """The Connector saves a work the library holds as an item of its own, with the PDF."""
    storage = Storage(tmp_path)
    cite(paper, "smith2020")
    with_doi(paper, "smith2020")
    fake = FakeBBT({1: {"smith2020": None, "smithTitle2020": [storage.file("a.pdf", PDF)]}},
                   [item("smith2020"), item("smithTitle2020")])  # fmt: skip
    assert run(paper, monkeypatch, fake, "--no-fetch") == 0
    out = capsys.readouterr().out
    assert (sources(paper) / "smith2020.pdf").read_bytes() == PDF
    assert record(paper)["files"]["smith2020.pdf"]["from"] == "zotero"
    assert "Zotero also holds this work as @smithTitle2020 (DOI 10.1000/abc.1)" in out
    assert "merge the two in Zotero" in out
    assert "keep the citation key smith2020" in out
    assert "from Zotero's item @smithTitle2020, of the same DOI" in out
    assert "No copy for" not in out


def test_a_work_zotero_holds_under_another_key_alone_is_said_so(
    paper, tmp_path, monkeypatch, capsys
):
    storage = Storage(tmp_path)
    cite(paper, "smith2020")
    with_doi(paper, "smith2020")
    fake = FakeBBT({1: {"smithTitle2020": [storage.file("a.pdf", PDF)]}}, [item("smithTitle2020")])
    assert run(paper, monkeypatch, fake, "--no-fetch") == 0
    out = capsys.readouterr().out
    assert "Zotero holds this work as @smithTitle2020 (DOI 10.1000/abc.1)" in out
    assert "and not as @smith2020" in out
    assert (sources(paper) / "smith2020.pdf").read_bytes() == PDF


def test_a_second_item_is_looked_for_only_where_there_is_no_copy_and_a_doi(
    paper, tmp_path, monkeypatch
):
    storage = Storage(tmp_path)
    cite(paper, "smith2020")
    held = {1: {"smith2020": [storage.file("a.pdf", PDF)]}}
    with_doi(paper, "smith2020")
    fake = FakeBBT(held, [item("smith2020"), item("other2020")])
    sync(paper, monkeypatch, fake)  # the work's own item has it
    assert not [call for call in fake.calls if call[0] == "item.search"]
    fake = FakeBBT({1: {"smith2020": None}}, [item("smith2020"), item("other2020")])
    sync(paper, monkeypatch, fake)  # stored since
    assert not [call for call in fake.calls if call[0] == "item.search"]
    (sources(paper) / "smith2020.pdf").unlink()
    (paper / "literature" / "references.bib").unlink()
    sync(paper, monkeypatch, fake)  # no DOI to ask by
    assert not [call for call in fake.calls if call[0] == "item.search"]


def test_an_item_of_another_library_or_another_doi_is_no_second_item(paper, monkeypatch):
    cite(paper, "smith2020")
    with_doi(paper, "smith2020")
    fake = FakeBBT({1: {"smith2020": None}},
                   [item("smith2020"), item("theirs2020", library="A group"),
                    item("longer2020", doi="10.1000/abc.12")])  # fmt: skip
    outcomes = sync(paper, monkeypatch, fake)
    assert [one.status for one in outcomes] == [copies.NO_COPY]
    assert not any(call[0] == "item.attachments" and call[1][0] != "smith2020"
                   for call in fake.calls)  # fmt: skip


def test_the_second_item_s_files_are_asked_of_its_own_library(paper, tmp_path, monkeypatch):
    """Round 1 of #903: asked by its key alone, another library's item of that key answered."""
    storage = Storage(tmp_path)
    cite(paper, "smith2020")
    with_doi(paper, "smith2020")
    fake = FakeBBT({1: {"smith2020a": [storage.file("wrong.pdf", PDF + b"another work")]},
                    4: {"smith2020": None, "smith2020a": [storage.file("right.pdf", PDF)]}},
                   [item("smith2020", library="A group"),
                    item("smith2020a", library="A group")])  # fmt: skip
    sync(paper, monkeypatch, fake)
    assert (sources(paper) / "smith2020.pdf").read_bytes() == PDF


def test_a_key_two_libraries_hold_is_the_item_that_was_asked(paper, tmp_path, monkeypatch):
    """Round 2 of #903: a group's item of the cited key was taken for the one My Library holds."""
    storage = Storage(tmp_path)
    cite(paper, "smith2020")
    with_doi(paper, "smith2020")
    fake = FakeBBT({1: {"smith2020": None},
                    4: {"smith2020": None, "smith2020a": [storage.file("a.pdf", PDF)]}},
                   [item("smith2020", library="A group"),
                    item("smith2020a", library="A group")])  # fmt: skip
    assert [one.status for one in sync(paper, monkeypatch, fake)] == [copies.NO_COPY]
    both = [item("smith2020", library="A group"), item("smith2020a", library="A group"),
            item("smith2020"), item("b2020")]  # fmt: skip
    fake = FakeBBT({1: {"smith2020": None, "b2020": [storage.file("b.pdf", PDF + b"mine")]},
                    4: {"smith2020": None, "smith2020a": [storage.file("c.pdf", PDF)]}}, both)
    sync(paper, monkeypatch, fake)
    assert (sources(paper) / "smith2020.pdf").read_bytes() == PDF + b"mine"


def test_two_groups_of_one_name_are_neither_the_library_of_an_item(paper, tmp_path, monkeypatch):
    storage = Storage(tmp_path)
    cite(paper, "smith2020")
    with_doi(paper, "smith2020")

    class Twice(FakeBBT):
        def __call__(self, method: str, params, timeout: int = 20):
            if method == "user.groups":
                return [{"id": 1, "name": "My Library"}, {"id": 4, "name": "A group"},
                        {"id": 5, "name": "A group"}]  # fmt: skip
            return super().__call__(method, params, timeout)

    fake = Twice({4: {"smith2020": None, "b2020": [storage.file("a.pdf", PDF)]}, 5: {}},
                 [item("smith2020", library="A group"), item("b2020", library="A group")])
    assert [one.status for one in sync(paper, monkeypatch, fake)] == [copies.NO_COPY]
    # Nor where Zotero does not hold the cited key (round 3).
    fake = Twice({4: {"b2020": [storage.file("b.pdf", PDF)]}, 5: {}},
                 [item("b2020", library="A group")])  # fmt: skip
    assert [one.status for one in sync(paper, monkeypatch, fake)] == [copies.NO_COPY]


def test_a_second_item_s_pdf_that_is_not_here_is_said_so(paper, tmp_path, monkeypatch, capsys):
    storage = Storage(tmp_path)
    cite(paper, "smith2020")
    with_doi(paper, "smith2020")
    fake = FakeBBT({1: {"smith2020": None, "b2020": [storage.absent("a.pdf")]}},
                   [item("smith2020"), item("b2020")])  # fmt: skip
    assert run(paper, monkeypatch, fake, "--no-fetch") == 0
    said = "a PDF of @b2020, of the same DOI, is not on this computer, or cannot be read"
    # In the work's own line and in the list of works with no copy, once in each.
    assert capsys.readouterr().out.count(said) == 2
    # Its text here is not it (round 3 of #903).
    held = [storage.text_only("a.pdf", "x")]
    fake = FakeBBT({1: {"smith2020": None, "b2020": held}}, [item("smith2020"), item("b2020")])
    assert run(paper, monkeypatch, fake, "--no-fetch") == 0
    assert capsys.readouterr().out.count(said) == 2
    assert list(sources(paper).glob("smith2020*")) == []


def test_the_user_s_own_library_is_named_as_zotero_names_it(paper, tmp_path, monkeypatch):
    """Round 3 of #903: "My Library" in an English Zotero, "Ma bibliothèque" in a French one."""
    storage = Storage(tmp_path)
    cite(paper, "smith2020")
    with_doi(paper, "smith2020")
    here = "Ma bibliothèque"

    class French(FakeBBT):
        def __call__(self, method: str, params, timeout: int = 20):
            if method == "user.groups":
                return [{"id": 1, "name": here}]
            if method == "item.attachments" and params[1:] == [here]:
                params = [params[0], 1]
            return super().__call__(method, params, timeout)

    fake = French({1: {"smith2020": None, "b2020": [storage.file("a.pdf", PDF)]}},
                  [item("smith2020", library=here), item("b2020", library=here)])  # fmt: skip
    sync(paper, monkeypatch, fake)
    assert (sources(paper) / "smith2020.pdf").read_bytes() == PDF


def test_two_of_the_work_s_own_pdfs_not_downloaded_take_none_of_another(
    paper, tmp_path, monkeypatch
):
    storage = Storage(tmp_path)
    cite(paper, "smith2020")
    with_doi(paper, "smith2020")
    own = [storage.text_only("a.pdf", "x"), storage.text_only("s.pdf", "y")]
    fake = FakeBBT({1: {"smith2020": own, "b2020": [storage.file("c.pdf", PDF)]}},
                   [item("smith2020"), item("b2020")])  # fmt: skip
    sync(paper, monkeypatch, fake)
    assert not (sources(paper) / "smith2020.pdf").exists()


def test_a_second_item_of_two_pdfs_gives_neither(paper, tmp_path, monkeypatch, capsys):
    """Round 5 of #903: the one that was here, a supplement, was filed as the work. Round 7: and
    where the other was here and could not be read; and across two items."""
    storage = Storage(tmp_path)
    cite(paper, "smith2020")
    with_doi(paper, "smith2020")
    real = copies.digest

    def locked(path: Path):
        if path.name == "locked.pdf":
            raise PermissionError("in use")
        return real(path)

    monkeypatch.setattr(copies, "digest", locked)
    for other in (storage.absent("a.pdf"), storage.file("locked.pdf", PDF + b"article")):
        mine = storage.file("s.pdf", PDF)
        for held in ({"b2020": [other, mine]}, {"b2020": [other], "c2020": [mine]}):
            fake = FakeBBT({1: {"smith2020": None, **held}},
                           [item("smith2020"), *(item(key) for key in held)])  # fmt: skip
            assert run(paper, monkeypatch, fake, "--no-fetch") == 0
            out = capsys.readouterr().out
            assert "a PDF of @b2020, of the same DOI, is not on" in out
            assert f"the PDF of @{list(held)[-1]} that is here is not taken" in out
            assert not (sources(paper) / "smith2020.pdf").exists()


@pytest.mark.parametrize("all_here", [True, False])
def test_the_pdfs_of_one_other_item_are_held_to_another_s(
    paper, tmp_path, monkeypatch, all_here: bool
):
    """Round 6 of #903: an item of several PDFs was passed over, and a third's was filed."""
    storage = Storage(tmp_path)
    cite(paper, "smith2020")
    with_doi(paper, "smith2020")
    held = [storage.file("a.pdf", PDF) if all_here else storage.absent("a.pdf"),
            storage.file("s.pdf", PDF + b"s")]  # fmt: skip
    fake = FakeBBT({1: {"smith2020": None, "b2020": held,
                        "c2020": [storage.file("t.pdf", PDF + b"s")]}},
                   [item("smith2020"), item("b2020"), item("c2020")])  # fmt: skip
    outcomes = sync(paper, monkeypatch, fake)
    assert not (sources(paper) / "smith2020.pdf").exists()
    assert copies.NO_COPY in {one.status for one in outcomes}


def test_one_pdf_twice_under_the_second_item_is_one(paper, tmp_path, monkeypatch):
    storage = Storage(tmp_path)
    cite(paper, "smith2020")
    with_doi(paper, "smith2020")
    held = [storage.file("a.pdf", PDF), storage.file("a (1).pdf", PDF)]
    fake = FakeBBT({1: {"smith2020": None, "b2020": held}}, [item("smith2020"), item("b2020")])
    sync(paper, monkeypatch, fake)
    assert (sources(paper) / "smith2020.pdf").read_bytes() == PDF


def test_a_path_written_another_way_is_the_same_file(paper, tmp_path, monkeypatch):
    """Round 4 of #903: a doubled separator, as of a linked file, stopped the run."""
    storage = Storage(tmp_path)
    cite(paper, "smith2020")
    with_doi(paper, "smith2020")
    held = storage.file("a.pdf", PDF)
    plain = dict(held)
    held["path"] = held["path"].replace("a.pdf", "./a.pdf").replace("storage", "storage/")
    # And the same file under two items, spelled two ways (round 8).
    for both in ({"b2020": [held]}, {"b2020": [held], "c2020": [plain]}):
        (sources(paper) / "smith2020.pdf").unlink(missing_ok=True)
        fake = FakeBBT({1: {"smith2020": None, **both}},
                       [item("smith2020"), *(item(key) for key in both)])  # fmt: skip
        sync(paper, monkeypatch, fake)
        assert (sources(paper) / "smith2020.pdf").read_bytes() == PDF


@pytest.mark.parametrize("here", [True, False], ids=["here", "not downloaded"])
def test_two_saved_pages_of_the_work_keep_no_second_item_from_being_asked(
    paper, tmp_path, monkeypatch, here: bool
):
    storage = Storage(tmp_path)
    cite(paper, "smith2020")
    with_doi(paper, "smith2020")
    own = [storage.file("a.html", b"<html>a</html>"), storage.file("b.html", b"<html>b</html>")]
    if not here:
        own = [storage.text_only("a.html", "x"), storage.text_only("b.html", "y")]
    fake = FakeBBT({1: {"smith2020": own, "b2020": [storage.file("c.pdf", PDF)]}},
                   [item("smith2020"), item("b2020")])  # fmt: skip
    sync(paper, monkeypatch, fake)
    assert (sources(paper) / "smith2020.pdf").read_bytes() == PDF


def test_a_work_whose_own_pdfs_differ_takes_none_of_another_item(
    paper, tmp_path, monkeypatch, capsys
):
    """Round 1 of #903: the refusal of the two counted as no full text, and was not said."""
    storage = Storage(tmp_path)
    cite(paper, "smith2020")
    with_doi(paper, "smith2020")
    own = [storage.file("a.pdf", PDF), storage.file("s.pdf", PDF + b"s")]
    fake = FakeBBT({1: {"smith2020": own, "b2020": [storage.file("c.pdf", PDF + b"s")]}},
                   [item("smith2020"), item("b2020")])  # fmt: skip
    assert run(paper, monkeypatch, fake, "--no-fetch") == 0
    assert "2 .pdf files that differ" in capsys.readouterr().out
    assert not (sources(paper) / "smith2020.pdf").exists()


def test_a_second_item_s_saved_page_is_not_the_work(paper, tmp_path, monkeypatch):
    """Round 1 of #903: it counted as the full text, and the web was not asked."""
    storage = Storage(tmp_path)
    cite(paper, "smith2020")
    with_doi(paper, "smith2020")
    fake = FakeBBT({1: {"smith2020": None, "b2020": [
        storage.file("page.html", b"<html>sign in</html>"), storage.text_only("c.pdf", "words")]}},
        [item("smith2020"), item("b2020")])  # fmt: skip
    monkeypatch.setattr(client, "rpc", fake)
    asked = []
    copies.sync(load_project(paper)[0], today=date(2026, 10, 20),
                web=lambda key: (asked.append(key), ([], ["nothing open"]))[1])  # fmt: skip
    assert asked == ["smith2020"] and list(sources(paper).glob("smith2020*")) == []


def test_an_item_the_search_gives_alone_is_none_of_a_work_zotero_holds(
    paper, tmp_path, monkeypatch
):
    """Round 1 of #903: the cited item's DOI in another field, a group's item was its second."""
    storage = Storage(tmp_path)
    cite(paper, "smith2020")
    with_doi(paper, "smith2020")
    fake = FakeBBT({1: {"smith2020": None}, 4: {"theirs2020": [storage.file("a.pdf", PDF)]}},
                   [item("theirs2020", library="A group")])  # fmt: skip
    outcomes = sync(paper, monkeypatch, fake)
    assert [one.status for one in outcomes] == [copies.NO_COPY]


@pytest.mark.parametrize(("titles", "same"), [
    (("A title", "A title"), True), (("A title.", "A Title"), True),
    (("A café — a cohort", "A cafe\u0301: a cohort"), True), (("", ""), False),
    (("A title", "Another abstract"), False), (("A title", "A title: a cohort study"), False),
    (("Adverse events", "Adverse events: Part A"), False),
    (("Statins", "Statins and muscle"), False), (("Part 1.1", "Part 11"), False),
    (("CD4+ T cells", "CD4\u2212 T cells"), False),
])
def test_an_item_of_the_same_doi_is_the_same_work_by_its_title(
    paper, tmp_path, monkeypatch, titles, same: bool
):
    """Round 1 of #903: a supplement's abstracts are entered under one DOI."""
    storage = Storage(tmp_path)
    cite(paper, "smith2020")
    with_doi(paper, "smith2020")
    held = [item("smith2020", title=titles[0]), item("b2020", title=titles[1])]
    fake = FakeBBT({1: {"smith2020": None, "b2020": [storage.file("a.pdf", PDF)]}}, held)
    sync(paper, monkeypatch, fake)
    assert (sources(paper) / "smith2020.pdf").exists() is same


def test_a_work_the_manuscript_cites_is_no_second_item_of_another(paper, tmp_path, monkeypatch):
    storage = Storage(tmp_path)
    cite(paper, "smith2020", "b2020")
    with_doi(paper, "smith2020")
    fake = FakeBBT({1: {"smith2020": None, "b2020": [storage.file("a.pdf", PDF)]}},
                   [item("smith2020"), item("b2020")])  # fmt: skip
    outcomes = sync(paper, monkeypatch, fake)
    assert copies.TWIN not in {one.status for one in outcomes}
    assert not (sources(paper) / "smith2020.pdf").exists()
    assert (sources(paper) / "b2020.pdf").exists()


def test_the_item_that_gave_the_file_is_the_one_named(paper, tmp_path, monkeypatch, capsys):
    storage = Storage(tmp_path)
    cite(paper, "smith2020")
    with_doi(paper, "smith2020")
    fake = FakeBBT({1: {"smith2020": None, "b2020": None, "c2020": [storage.file("a.pdf", PDF)]}},
                   [item("smith2020"), item("b2020"), item("c2020")])  # fmt: skip
    assert run(paper, monkeypatch, fake, "--no-fetch") == 0
    out = capsys.readouterr().out
    assert "from Zotero's item @c2020, of the same DOI" in out
    assert "also holds this work as @b2020, @c2020" in out


def test_two_different_pdfs_among_the_second_items_are_refused_rather_than_one_guessed(
    paper, tmp_path, monkeypatch, capsys
):
    storage = Storage(tmp_path)
    cite(paper, "smith2020")
    with_doi(paper, "smith2020")
    fake = FakeBBT({1: {"smith2020": None, "b2020": [storage.file("a.pdf", PDF)],
                        "c2020": [storage.file("b.pdf", PDF + b"other")]}},
                   [item("smith2020"), item("b2020"), item("c2020")])  # fmt: skip
    assert run(paper, monkeypatch, fake, "--no-fetch") == 0
    out = capsys.readouterr().out
    assert "2 .pdf files that differ" in out and "@b2020, @c2020" in out
    assert not (sources(paper) / "smith2020.pdf").exists()


def test_a_better_bibtex_that_takes_no_condition_gives_no_second_item(paper, monkeypatch):
    cite(paper, "smith2020")
    with_doi(paper, "smith2020")

    class Old(FakeBBT):
        def __call__(self, method: str, params, timeout: int = 20):
            if method == "item.search":
                raise ZoteroRefused("Better BibTeX refused item.search")
            return super().__call__(method, params, timeout)

    outcomes = sync(paper, monkeypatch, Old({1: {"smith2020": None}}))
    assert [one.status for one in outcomes] == [copies.NO_COPY]


def test_a_folder_of_pdfs_asks_zotero_for_no_second_item(paper, tmp_path, monkeypatch):
    cite(paper, "smith2020")
    with_doi(paper, "smith2020")
    folder = tmp_path / "pdfs"
    folder.mkdir()
    fake = FakeBBT({}, [])
    assert run(paper, monkeypatch, fake, "--from", str(folder), "--no-fetch") == 0
    assert fake.calls == []
