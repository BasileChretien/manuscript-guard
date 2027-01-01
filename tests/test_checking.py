"""Sending a manuscript's numbers to a co-author, and taking their answers back.

The thing being protected here is a person's word. A co-author says "yes, the source says that",
and months later someone has to know what exactly they said yes to. So the tests are mostly
about the digest: that it covers what they read, that it does not cover how it was drawn, and
that an answer about text the project no longer has is refused rather than recorded.
"""

from __future__ import annotations

import base64
import json
import re
from pathlib import Path

import pytest
import yaml
from conftest import before_the_example_cited_a_doi

from manuscript_guard.checking import (
    AnswersError,
    BundleError,
    ItemsError,
    build_bundle,
    import_answers,
    load_items,
    status,
)
from manuscript_guard.checking.items import digest_of

#: A one-pixel PNG: the smallest thing that is really an image.
PIXEL = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg=="
)


def write_items(root: Path, items: list[dict] | None = None, *, title: str = "A paper") -> Path:
    """An items file of the shape a project writes, with one image on disk beside it."""
    (root / "checks" / "evidence").mkdir(parents=True, exist_ok=True)
    (root / "checks" / "evidence" / "page.png").write_bytes(PIXEL)
    document = {
        "schema": "manuscript-guard/checking/1",
        "title": title,
        "groups": [
            {
                "id": "literature",
                "title": "Numbers from the literature",
                "ask": "Does the source say this number?",
                "seconds": 25,
            },
            {"id": "claim", "title": "Cited statements", "ask": "Does the paper say this?"},
        ],
        "items": items
        if items is not None
        else [
            {
                "id": "lit-1",
                "group": "literature",
                "title": "18.4 % of the treated group",
                "facts": [["Value as printed", "18.4"]],
                "sentences": [
                    {"text": "Among the 94 patients who changed treatment ... (18.4%).",
                     "line": 510, "section": "Treatment patterns", "mark": ["18.4"]}
                ],
                "evidence": [
                    {"kind": "image", "caption": "page 65", "file": "evidence/page.png"},
                    {"kind": "text", "caption": "the source", "line": 212,
                     "lines": [[212, "changed treatment (17 individuals, 18.4%)"]]},
                ],
            },
            {
                "id": "claim-1",
                "group": "claim",
                "title": "Arrests reflect enforcement",
                "sentences": [{"text": "Arrests mainly reflect enforcement.", "line": 594}],
            },
        ],
    }
    path = root / "checks" / "items.json"
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    return path


def answers_for(items, *, by: str, statuses: dict[str, str], bundle: str = "b1") -> dict:
    return {
        "schema": "manuscript-guard/checking-answers/1",
        "bundle": bundle,
        "by": by,
        "answers": [
            {
                "id": item["id"],
                "digest": item["digest"],
                "status": statuses[item["id"]],
                # Every answer but ok says why, as the page asks and import requires.
                "note": "" if statuses[item["id"]] == "ok" else "the source says otherwise",
                "at": "2026-10-08T09:00:00",
            }
            for item in items.items
            if item["id"] in statuses
        ],
    }


# ---------------------------------------------------------------- the items and their digest


def test_the_digest_covers_what_a_person_read(tmp_path: Path) -> None:
    """Their yes is about this value in these sentences. Change either and it is another item."""
    item = {"id": "a", "group": "g", "title": "t", "facts": [["Value", "18.4"]],
            "sentences": [{"text": "A sentence.", "line": 1, "section": "S"}]}
    before = digest_of(item)
    assert digest_of({**item, "title": "another title"}) != before
    assert digest_of({**item, "facts": [["Value", "18.5"]]}) != before
    reworded = {**item, "sentences": [{"text": "Another sentence.", "line": 1, "section": "S"}]}
    assert digest_of(reworded) != before


def test_the_digest_does_not_cover_where_the_sentence_sits(tmp_path: Path) -> None:
    """A paragraph added to the Introduction moves every line below it and changes not one
    sentence. With the line in the digest, that edit would refuse every answer in the paper."""
    item = {"id": "a", "group": "g", "title": "t", "facts": [["Value", "18.4"]],
            "sentences": [{"text": "A sentence.", "line": 11, "section": "S"}]}
    moved = {**item, "sentences": [{"text": "A sentence.", "line": 94, "section": "S"}]}
    assert digest_of(moved) == digest_of(item)
    elsewhere = {**item, "sentences": [{"text": "A sentence.", "line": 11, "section": "Other"}]}
    assert digest_of(elsewhere) != digest_of(item)


def test_the_digest_does_not_cover_how_the_evidence_was_drawn(tmp_path: Path) -> None:
    """A page re-rendered larger is the same page, and a co-author's answer still stands."""
    item = {"id": "a", "group": "g", "title": "t",
            "evidence": [{"kind": "image", "file": "evidence/page.png"}]}
    assert digest_of(item) == digest_of(
        {**item, "evidence": [{"kind": "image", "file": "evidence/page@2x.png"}]}
    )


def test_items_that_do_not_fit_the_schema_say_so(tmp_path: Path) -> None:
    path = write_items(tmp_path, items=[{"id": "x", "group": "literature"}])  # no title
    with pytest.raises(ItemsError, match="does not fit the schema"):
        load_items(tmp_path, path)


def test_an_item_in_no_declared_group_is_refused(tmp_path: Path) -> None:
    path = write_items(tmp_path, items=[{"id": "x", "group": "nowhere", "title": "t"}])
    with pytest.raises(ItemsError, match="not one of"):
        load_items(tmp_path, path)


def test_two_items_with_one_id_are_refused(tmp_path: Path) -> None:
    """Answers are keyed by id; two items sharing one would record each other's."""
    twice = [
        {"id": "x", "group": "claim", "title": "a"},
        {"id": "x", "group": "claim", "title": "b"},
    ]
    path = write_items(tmp_path, items=twice)
    with pytest.raises(ItemsError, match="appears twice"):
        load_items(tmp_path, path)


def test_a_missing_items_file_names_the_schema(tmp_path: Path) -> None:
    with pytest.raises(ItemsError, match="checking.schema.json"):
        load_items(tmp_path)


# ---------------------------------------------------------------- the file a co-author opens


def test_the_bundle_is_one_file_that_asks_the_network_for_nothing(tmp_path: Path) -> None:
    """A co-author opens it on a hospital laptop with no connection, from wherever their mail
    client put it. Anything fetched at open time is a thing that will not be there."""
    items = load_items(tmp_path, write_items(tmp_path))
    out, size = build_bundle(items, person="Ada Example", title="A paper",
                             out=tmp_path / "check.html", to="the corresponding author")
    page = out.read_text(encoding="utf-8")
    assert size > 1000
    assert "data:image/png;base64," in page, "the image is carried, not referenced"
    assert "evidence/page.png" not in page, "and its path is gone with it"
    assert page.count("data:image/png;base64,") == 1, "and carried once"
    for fetched in ("src=\"http", "href=\"http", "@import", "fetch(", "XMLHttpRequest"):
        assert fetched not in page, f"the page reaches for {fetched}"


def test_the_bundle_carries_the_items_and_who_it_is_for(tmp_path: Path) -> None:
    items = load_items(tmp_path, write_items(tmp_path))
    out, _ = build_bundle(items, person="Blaise Sample", title="A paper",
                          out=tmp_path / "check.html")
    page = out.read_text(encoding="utf-8")
    assert "Blaise Sample" in page
    assert "18.4 % of the treated group" in page
    assert "Does the source say this number?" in page
    assert "answers-blaise-sample.json" in page, "the file they send back is named for them"


def test_a_bundle_with_no_name_is_refused(tmp_path: Path) -> None:
    """A decision is recorded under a person's name; an anonymous one records nothing."""
    items = load_items(tmp_path, write_items(tmp_path))
    with pytest.raises(BundleError, match="who the file is for"):
        build_bundle(items, person="  ", title="A paper", out=tmp_path / "check.html")


def test_evidence_that_is_not_there_is_named(tmp_path: Path) -> None:
    items = load_items(tmp_path, write_items(tmp_path))
    (tmp_path / "checks" / "evidence" / "page.png").unlink()
    with pytest.raises(BundleError, match="is named as evidence and is not there"):
        build_bundle(items, person="A Person", title="A paper", out=tmp_path / "check.html")


def test_an_image_too_large_to_send_is_refused(tmp_path: Path) -> None:
    """One file has to arrive. A page rendered at 600 dpi is how it stops arriving."""
    from manuscript_guard.checking import bundle as module

    items = load_items(tmp_path, write_items(tmp_path))
    (tmp_path / "checks" / "evidence" / "page.png").write_bytes(PIXEL + b"\0" * 2048)
    original = module.MAX_IMAGE_BYTES
    try:
        module.MAX_IMAGE_BYTES = 1024
        with pytest.raises(BundleError, match="Render the page smaller"):
            build_bundle(items, person="A Person", title="A paper", out=tmp_path / "check.html")
    finally:
        module.MAX_IMAGE_BYTES = original


def test_a_script_ending_inside_the_data_cannot_end_the_page(tmp_path: Path) -> None:
    """A manuscript sentence may contain anything, `</script>` included, and the page that
    carries it must still be the page."""
    items = load_items(
        tmp_path,
        write_items(
            tmp_path,
            items=[{"id": "x", "group": "claim", "title": "t",
                    "sentences": [{"text": "A sentence with </script> in it."}]}],
        ),
    )
    out, _ = build_bundle(items, person="A Person", title="A paper", out=tmp_path / "check.html")
    page = out.read_text(encoding="utf-8")
    assert "\\u003c/script>" in page
    assert page.count("</script>") == 1, "only the page's own script element ends"


def test_a_comment_opened_inside_the_data_cannot_take_the_page_with_it(tmp_path: Path) -> None:
    """`<!--` and then `<script` in an item put the browser's parser where the page's own
    `</script>` closes nothing, with only `</` escaped. No `<` of the data reaches the page."""
    import json as json_module

    text = "A sentence with <!-- and <script> in it."
    items = load_items(
        tmp_path,
        write_items(
            tmp_path,
            items=[{"id": "x", "group": "claim", "title": "t", "sentences": [{"text": text}]}],
        ),
    )
    out, _ = build_bundle(items, person="A Person", title="A paper", out=tmp_path / "check.html")
    page = out.read_text(encoding="utf-8")
    script = page[page.rindex("<script>") + len("<script>") : page.rindex("</script>")]
    data = script[script.index("const BUNDLE = ") + len("const BUNDLE = ") : script.index(";\n")]
    assert "<" not in data
    assert json_module.loads(data)["items"][0]["sentences"][0]["text"] == text


def test_a_page_refused_for_its_size_is_not_left_on_disk(tmp_path: Path) -> None:
    """It was written and then refused, so the file a person was told not to send was there to
    be sent."""
    from manuscript_guard.checking import bundle as module

    items = load_items(tmp_path, write_items(tmp_path))
    out = tmp_path / "check.html"
    original = module.MAX_BUNDLE_BYTES
    try:
        module.MAX_BUNDLE_BYTES = 1024
        with pytest.raises(BundleError, match="would come to"):
            build_bundle(items, person="A Person", title="A paper", out=out)
    finally:
        module.MAX_BUNDLE_BYTES = original
    assert not out.exists()


# ---------------------------------------------------------------- what comes back


def test_answers_are_recorded_under_the_name_of_whoever_made_them(tmp_path: Path) -> None:
    items = load_items(tmp_path, write_items(tmp_path))
    answers = tmp_path / "answers.json"
    answers.write_text(
        json.dumps(
            answers_for(items, by="Ada Example", statuses={"lit-1": "ok", "claim-1": "wrong"})
        ),
        encoding="utf-8",
    )
    brought = import_answers(tmp_path, answers, items)
    assert brought.by == "Ada Example"
    assert {d.id: d.status for d in brought.recorded} == {"lit-1": "ok", "claim-1": "wrong"}
    written = (tmp_path / "checks" / "decisions.csv").read_text(encoding="utf-8")
    assert "Ada Example" in written and "lit-1" in written


def test_an_answer_about_an_item_that_has_changed_counts_for_nothing(tmp_path: Path) -> None:
    """The sentence was reworded after they read it. Their yes is about text nobody has now, so
    the item is outstanding again rather than silently confirmed."""
    path = write_items(tmp_path)
    items = load_items(tmp_path, path)
    answers = tmp_path / "answers.json"
    answers.write_text(
        json.dumps(answers_for(items, by="A Person", statuses={"lit-1": "ok", "claim-1": "ok"})),
        encoding="utf-8",
    )

    document = json.loads(path.read_text(encoding="utf-8"))
    document["items"][0]["sentences"][0]["text"] = (
        "Among patients who changed treatment ... (18.4%)."
    )
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    moved = load_items(tmp_path, path)

    brought = import_answers(tmp_path, answers, moved)
    assert [d.id for d in brought.recorded] == ["claim-1"]
    # Named by its title, not by the twelve hex characters of its id: whoever reads this refusal
    # has to find the thing and ask somebody about it again.
    assert brought.stale and brought.stale[0][0] == "18.4 % of the treated group"
    assert brought.stale[0][0] != "lit-1"
    assert "changed after it was checked" in brought.stale[0][1]
    assert status(tmp_path, moved).outstanding == 1
    # Written down all the same, with the digest they saw (decision 3 of 2026-10-28).
    (kept,) = brought.kept
    assert kept.id == "lit-1" and kept.digest == items.items[0]["digest"]


def test_an_answer_to_an_item_this_project_does_not_have_counts_for_nothing(
    tmp_path: Path,
) -> None:
    items = load_items(tmp_path, write_items(tmp_path))
    answers = tmp_path / "answers.json"
    answers.write_text(
        json.dumps(
            {
                "schema": "manuscript-guard/checking-answers/1",
                "by": "A Person",
                "answers": [{"id": "from-another-paper", "digest": "x", "status": "ok"}],
            }
        ),
        encoding="utf-8",
    )
    brought = import_answers(tmp_path, answers, items)
    assert brought.recorded == () and brought.unknown == ("from-another-paper",)


def test_an_answers_file_with_no_name_is_refused(tmp_path: Path) -> None:
    items = load_items(tmp_path, write_items(tmp_path))
    answers = tmp_path / "answers.json"
    answers.write_text(
        json.dumps({"schema": "manuscript-guard/checking-answers/1", "answers": []}),
        encoding="utf-8",
    )
    with pytest.raises(AnswersError, match="does not say who made it"):
        import_answers(tmp_path, answers, items)


def test_something_that_is_not_an_answers_file_is_refused(tmp_path: Path) -> None:
    items = load_items(tmp_path, write_items(tmp_path))
    answers = tmp_path / "answers.json"
    answers.write_text("the co-author pasted the email instead", encoding="utf-8")
    with pytest.raises(AnswersError, match="not an answers file"):
        import_answers(tmp_path, answers, items)


# ---------------------------------------------------------------- where the round stands


def test_two_people_disagreeing_about_one_item_is_reported(tmp_path: Path) -> None:
    """The reason for sending the same items to two readers is this moment, and it has to be
    visible rather than resolved by whoever imported last."""
    items = load_items(tmp_path, write_items(tmp_path))
    for person, said in (("Ada Example", "ok"), ("Blaise Sample", "wrong")):
        answers = tmp_path / f"answers-{person[:3]}.json"
        answers.write_text(
            json.dumps(answers_for(items, by=person, statuses={"lit-1": said})), encoding="utf-8"
        )
        import_answers(tmp_path, answers, items)

    standing = status(tmp_path, items)
    assert standing.people == ("Ada Example", "Blaise Sample")
    assert standing.outstanding == 1, "claim-1 is still nobody's"
    assert len(standing.disagreements) == 1
    identifier, decisions = standing.disagreements[0]
    assert identifier == "lit-1"
    assert {d.by: d.status for d in decisions} == {"Ada Example": "ok", "Blaise Sample": "wrong"}


def test_the_latest_answer_by_one_person_is_the_one_that_counts(tmp_path: Path) -> None:
    """They changed their mind, which is allowed; the earlier answer stays in the file."""
    items = load_items(tmp_path, write_items(tmp_path))
    for said in ("wrong", "ok"):
        answers = tmp_path / f"answers-{said}.json"
        answers.write_text(
            json.dumps(answers_for(items, by="A Person", statuses={"lit-1": said})),
            encoding="utf-8",
        )
        import_answers(tmp_path, answers, items)

    standing = status(tmp_path, items)
    assert standing.by_person["A Person"] == {"ok": 1}
    assert standing.disagreements == ()
    assert (tmp_path / "checks" / "decisions.csv").read_text(encoding="utf-8").count("lit-1") == 2


def test_the_answer_imported_last_counts_whatever_its_time_says(tmp_path: Path) -> None:
    """A known gap (DESIGN.md, Known gaps, "The latest decision is the latest imported, not the
    latest given"): of one person's two answers about an item as it is now, the one imported
    second counts, though its `at` is the earlier; imported the other way, the other does."""
    given = {"ok": "2026-10-08T09:00:00", "wrong": "2026-10-10T09:00:00"}
    for order in (("wrong", "ok"), ("ok", "wrong")):
        root = tmp_path / "-".join(order)
        root.mkdir()
        items = load_items(root, write_items(root))
        for said in order:
            document = answers_for(items, by="A Person", statuses={"lit-1": said})
            document["answers"][0]["at"] = given[said]
            import_answers(root, _send(root, f"{said}.json", document), items)
        assert status(root, items).by_person["A Person"] == {order[-1]: 1}, order


def test_a_flag_is_closed_by_its_maker_or_an_edit_and_not_by_another_persons_ok(
    tmp_path: Path,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "`coauthor-flag-open` is held to the person, not to
    the item"): a co-author's later ok on someone else's flag leaves it open; its maker's own
    later ok, or not sure, closes it; an edit to the sentence closes it, whatever the edit did,
    until the item is sent again, when the maker's answer decides once more and another's ok
    still does not."""
    from manuscript_guard.checking.recap import flags_of

    open_flag = [("A Person", "claim-1", "wrong")]

    def said(root: Path, items, by: str, answer: str, at: str) -> None:
        document = answers_for(items, by=by, statuses={"claim-1": answer})
        document["answers"][0]["at"] = at
        import_answers(root, _send(root, f"{by}-{answer}-{at[:10]}.json", document), items)

    def flagged(root: Path):
        root.mkdir()
        path = write_items(root)
        items = load_items(root, path)
        said(root, items, "A Person", "wrong", "2026-10-08T09:00:00")
        said(root, items, "Another Person", "ok", "2026-10-09T09:00:00")
        assert [(d.by, d.id, d.status) for d in flags_of(root, items)] == open_flag
        return path, items

    for closing in ("ok", "unsure"):
        root = tmp_path / closing
        _path, items = flagged(root)
        said(root, items, "A Person", closing, "2026-10-10T09:00:00")
        assert flags_of(root, items) == (), closing

    root = tmp_path / "edited"
    path, _items = flagged(root)
    document = json.loads(path.read_text(encoding="utf-8"))
    document["items"][1]["sentences"][0]["text"] = "Arrests mainly reflect enforcement, it seems."
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    edited = load_items(root, path)
    assert flags_of(root, edited) == ()
    # Sent again: the maker flags the new text, and another's ok on it leaves the flag open.
    said(root, edited, "A Person", "wrong", "2026-10-11T09:00:00")
    said(root, edited, "Another Person", "ok", "2026-10-12T09:00:00")
    assert [(d.by, d.id, d.status) for d in flags_of(root, edited)] == open_flag


def test_an_item_someone_has_already_checked_is_not_asked_again(tmp_path: Path) -> None:
    items = load_items(
        tmp_path,
        write_items(
            tmp_path,
            items=[
                {"id": "x", "group": "claim", "title": "t", "already": "checked on 2026-09-17"},
                {"id": "y", "group": "claim", "title": "u"},
            ],
        ),
    )
    assert [item["id"] for item in items.outstanding] == ["y"]
    assert status(tmp_path, items).already == 1


def test_a_passage_of_a_source_travels_as_evidence(tmp_path: Path) -> None:
    """The question "does the cited source say what this sentence says" needs the passage, which
    is neither a picture, a table, nor lines with numbers."""
    items = load_items(
        tmp_path,
        write_items(
            tmp_path,
            items=[
                {
                    "id": "c1",
                    "group": "claim",
                    "title": "Three epidemics",
                    "sentences": [{"text": "The review described two distinct periods."}],
                    "evidence": [
                        {
                            "kind": "quote",
                            "caption": "fictionalReview2011.pdf, page 1",
                            "text": "is characterised by two distinct periods of rising incidence",
                            "mark": ["two distinct periods"],
                        }
                    ],
                }
            ],
        ),
    )
    out, _ = build_bundle(items, person="A Person", title="A paper", out=tmp_path / "check.html")
    page = out.read_text(encoding="utf-8")
    assert "two distinct periods of rising incidence" in page
    assert '"kind":"quote"' in page.replace(" ", "")


# ---------------------------------------------------------------- what the toolkit finds itself
#
# The producer's job is to need nothing of the project but the files the project already keeps.
# What these hold is that each of the four kinds reaches a co-author as something a person can
# answer: a value with the sentence it was taken from, an author's degrees as words rather than
# as a list, a reference with its journal and year whichever dialect the .bib is written in.


def produced(root: Path) -> dict:
    """What this project offers, checked against the schema the same way a project's file is."""
    from manuscript_guard.checking.items import items_from
    from manuscript_guard.checking.produce import produce
    from manuscript_guard.cli import load_project

    project, _ = load_project(root)
    document, unread = produce(project)
    assert unread == (), f"this project's own files could not all be read: {unread}"
    items_from(document, root / "checks" / "items.json")  # refuses anything malformed
    return document


def only(document: dict, group: str) -> list[dict]:
    return [item for item in document["items"] if item["group"] == group]


def test_produce_finds_all_five_kinds_in_the_example(project: Path) -> None:
    document = produced(project)
    found = {item["group"] for item in document["items"]}
    assert found == {"literature", "claim", "methods", "reference", "author"}


def test_a_ledger_value_travels_with_the_quote_it_came_from(project: Path) -> None:
    item = next(i for i in only(produced(project), "literature") if "class_ror" in i["title"])
    quote = next(e for e in item["evidence"] if e["kind"] == "quote")
    assert "ROR 2.6" in quote["text"]
    assert "2.6" in quote["mark"]  # highlighted, so the eye lands on the number


def test_an_attested_value_travels_with_the_attestation(project: Path) -> None:
    """There is no quote and no stored file for one of these, by definition. What there is to
    check is the author's statement, and a co-author shown nothing cannot answer at all."""
    item = next(
        i for i in only(produced(project), "literature") if "withdrawn_estimate" in i["title"]
    )
    assert [e["kind"] for e in item["evidence"]] != ["none"]
    attestation = next(e for e in item["evidence"] if "attestation" in (e.get("caption") or ""))
    assert "printed report held in the hospital library" in attestation["note"]
    assert ["Attested by", "Ada Example"] in attestation["rows"]
    assert [
        "Source",
        "Fictional National Agency, annual pharmacovigilance report 2019, print edition",
    ] in item["facts"]


# What a co-author is told of a cited work this computer holds no copy of. The page shows the
# quotes and passages the author recorded and never the stored copy itself, so a work with no
# copy is one the co-author has to find for themselves, and the item says so in its own words.

#: The example's two cited works. Each is stored under its filed name, and the ledger reads the
#: signal's value from its abstract (`depth: abstract-only`), the cohort's from its full text.
SIGNAL, COHORT = "fictionalClassSignal2019", "fictionalHepaticCohort2021"


def _sources(root: Path) -> Path:
    return root / "literature" / "sources"


def _unstored_of(items: list[dict], key: str) -> list[dict]:
    return [entry for item in items for entry in item.get("unstored") or [] if entry["key"] == key]


def _ledger_names(root: Path, key: str, written: str) -> None:
    """Have the ledger name `written` as the source of the value quoted from `key`."""
    ledger = root / "literature" / "ledger.yaml"
    text = ledger.read_text(encoding="utf-8")
    line = f"source_file: sources/{key}.txt"
    assert text.count(line) == 1
    ledger.write_text(text.replace(line, f"source_file: {written}"), encoding="utf-8")


def _excepted_as(root: Path, instead: str, **fields) -> None:
    """The signal's exception, in the example's literature/exceptions.yaml, saying `instead`
    stands in, with `fields`; a field given None is taken out."""
    path = root / "literature" / "exceptions.yaml"
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    (entry,) = [one for one in document["works"] if one["key"] == SIGNAL]
    entry["instead"] = instead
    for name, value in fields.items():
        if value is None:
            entry.pop(name, None)
        else:
            entry[name] = value
    path.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")


def _all_full_text(root: Path) -> None:
    """The example with its one abstract-only value read from a full text."""
    ledger = root / "literature" / "ledger.yaml"
    text = ledger.read_text(encoding="utf-8")
    assert text.count("depth: abstract-only") == 1
    ledger.write_text(text.replace("depth: abstract-only", "depth: full-text"), encoding="utf-8")


def test_a_cited_statement_and_a_value_whose_work_has_no_copy_say_so(project: Path) -> None:
    (_sources(project) / f"{SIGNAL}.txt").unlink()
    document = produced(project)
    claims = only(document, "claim")
    citing = [item for item in claims if f"@{SIGNAL}" in dict(item["facts"])["Cites"]]
    assert citing
    for item in citing:
        (entry,) = _unstored_of([item], SIGNAL)
        assert entry["state"] == "nothing stored"
        assert f"No copy of @{SIGNAL} is stored" in entry["says"]
        assert "manuscript-guard sync-sources" in entry["says"]
        assert f"literature/sources/{SIGNAL}.pdf" in entry["says"]
    # The other work's copy is there, and nothing is said of it.
    assert not _unstored_of(claims, COHORT)
    assert not _unstored_of(only(document, "literature"), COHORT)
    # The value quoted from it: its quote is on the page, as the author copied it.
    value = next(i for i in only(document, "literature") if "class_ror" in i["title"])
    (entry,) = _unstored_of([value], SIGNAL)
    assert "as the author copied them" in entry["says"]


def test_a_work_of_which_only_the_abstract_is_stored_says_so(project: Path) -> None:
    sources = _sources(project)
    (sources / f"{SIGNAL}.txt").rename(sources / f"{SIGNAL}.abstract.txt")
    entries = _unstored_of(only(produced(project), "claim"), SIGNAL)
    assert entries and all(entry["state"] == "only its abstract" for entry in entries)
    assert f"Only the abstract of @{SIGNAL} is stored ({SIGNAL}.abstract.txt)" in entries[0]["says"]


def test_a_file_the_ledger_reads_as_an_abstract_is_only_the_abstract(project: Path) -> None:
    """Round 2 of #810: a file a ledger entry names counted as the work's full text whatever the
    entry's `depth: abstract-only` said, so a work of which only the abstract is held, saved
    under a name of its own, was said to be missing nothing. The depth says what the file is,
    under the work's filed name too, as the example's own signal is."""
    document = produced(project)
    for group in ("claim", "literature"):
        entries = _unstored_of(only(document, group), SIGNAL)
        assert entries and all(entry["state"] == "only its abstract" for entry in entries)
        assert f"Only the abstract of @{SIGNAL} is stored ({SIGNAL}.txt)" in entries[0]["says"]
    assert not _unstored_of(document["items"], COHORT)

    sources = _sources(project)
    (sources / f"{SIGNAL}.txt").rename(sources / "Signal 2019 abstract.txt")
    _ledger_names(project, SIGNAL, '"sources/Signal 2019 abstract.txt"')
    entries = _unstored_of(only(produced(project), "claim"), SIGNAL)
    assert entries and all(entry["state"] == "only its abstract" for entry in entries)
    assert "(Signal 2019 abstract.txt)" in entries[0]["says"]


def test_a_copy_kept_out_of_git_is_said_to_be_on_another_computer(project: Path) -> None:
    from kept_away import keep_away

    keep_away(project, f"{COHORT}.txt", COHORT)
    entries = _unstored_of(only(produced(project), "claim"), COHORT)
    assert entries
    assert entries[0]["state"] == "kept out of git, not on this computer"
    assert "not on the computer that built this page" in entries[0]["says"]


def test_a_sentence_shown_none_of_its_works_words_is_told_to_read_the_work(project: Path) -> None:
    """Both of the example's works have a value quoted from them, so a work cited with nothing
    quoted and nothing stored is added: its sentence shows the co-author the reference alone."""
    new = "fictionalRegistryReview2024"
    bib = project / "literature" / "references.bib"
    bib.write_text(bib.read_text(encoding="utf-8") + (
        f"\n@article{{{new},\n  title = {{A fictional review of registries}},\n"
        "  journal = {Fictional Journal},\n  year = {2024}\n}\n"), encoding="utf-8")  # fmt: skip
    main_md = project / "manuscript" / "main.md"
    sentence = f"\nRegistries of this kind are rarely complete [@{new}].\n"
    main_md.write_text(main_md.read_text(encoding="utf-8") + sentence, encoding="utf-8")
    claims = only(produced(project), "claim")
    item = next(i for i in claims if dict(i["facts"])["Cites"] == f"@{new}")
    assert not any(e["kind"] == "quote" for e in item["evidence"])
    (entry,) = _unstored_of([item], new)
    assert "this page shows none of its words" in entry["says"]
    assert 'answer "not sure"' in entry["says"]


def test_storing_a_copy_later_keeps_the_answers_given_without_it(project: Path) -> None:
    """What the page says of a missing copy is outside the digest: a co-author who answered
    about a sentence is not asked again because the author has since stored the work."""
    from manuscript_guard.cli import _checking_items, load_project

    _all_full_text(project)
    copy = (_sources(project) / f"{COHORT}.txt").read_bytes()
    (_sources(project) / f"{COHORT}.txt").unlink()
    items = _checking_items(load_project(project)[0], None)
    said = [item for item in items.items if item.get("unstored")]
    assert said
    answers = project / "a.json"
    answers.write_text(json.dumps(answers_for(items, by="Ada Example",
                                              statuses={i["id"]: "ok" for i in said})),
                       encoding="utf-8")  # fmt: skip
    import_answers(project, answers, items)
    (_sources(project) / f"{COHORT}.txt").write_bytes(copy)
    again = _checking_items(load_project(project)[0], None)
    assert not any(item.get("unstored") for item in again.items)
    standing = status(project, again)
    assert all(standing.answered.get(str(item["id"])) for item in said)


def test_build_lists_the_items_whose_work_has_no_copy_by_group_and_key(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from manuscript_guard.cli import main

    _all_full_text(project)
    capsys.readouterr()
    assert main(["checker", "build", str(project), "--for", "Ada Example"]) == 0
    assert "no copy stored" not in capsys.readouterr().out

    (_sources(project) / f"{SIGNAL}.txt").unlink()
    # A work with neither a copy nor an exception that counts keeps every page back (below):
    # one whose exception says nothing stands in is listed with the pages.
    _excepted_as(project, "nothing")
    assert main(["checker", "build", str(project), "--for", "Ada Example"]) == 0
    said = capsys.readouterr().out
    assert "cite a work with no copy stored on this computer" in said, said
    shown = "its exception (paywalled) is shown"
    assert f"Cited statements: @{SIGNAL}, 2 items (nothing stored; {shown})" in said, said
    assert f"Numbers from the literature: @{SIGNAL}, 1 item (nothing stored; {shown})" in said, said
    assert COHORT not in said.split("cite a work with no copy stored")[1]
    assert "sync-sources looks again at each run" in said
    assert f"  @{SIGNAL}: no DOI in literature/references.bib" in said.splitlines()
    assert all("link" not in entry
               for entry in _unstored_of(only(produced(project), "claim"), SIGNAL))  # fmt: skip


def test_build_lists_the_link_of_each_work_with_no_copy_once(project: Path, capsys) -> None:
    from manuscript_guard.cli import main

    (_sources(project) / f"{SIGNAL}.txt").unlink()
    _excepted_as(project, "nothing")
    bib = project / "literature" / "references.bib"
    text = bib.read_text(encoding="utf-8")
    for key in (SIGNAL, COHORT):
        text = text.replace(f"{{{key},\n", f"{{{key},\n  doi = {{10.5555/{key}}},\n")
    bib.write_text(text, encoding="utf-8")
    assert main(["checker", "build", str(project), "--for", "Ada Example"]) == 0
    said = capsys.readouterr().out
    link = f"https://doi.org/10.5555/{SIGNAL.lower()}"
    assert f"  @{SIGNAL}: {link}" in said.splitlines() and said.count("https://doi.org/") == 1
    entries = [entry for group in ("claim", "literature")
               for entry in _unstored_of(only(produced(project), group), SIGNAL)]  # fmt: skip
    assert len(entries) == 3 and {entry["link"] for entry in entries} == {link}


# Every cited work is gathered before the pages go out (Basile, 2026-12-11): stored, or written
# in literature/exceptions.yaml with why it cannot be had, what stands in and who says so. The
# page shows the exception in full beside the work, and `checker build` writes no page while a
# work the pages ask about has neither.


NEWLINE = chr(10)


def _pages(root: Path) -> list[Path]:
    return sorted((root / "checks").glob("check-*.html"))


def test_build_writes_no_page_while_a_cited_work_has_neither(project: Path, capsys) -> None:
    from manuscript_guard.cli import main

    (project / "literature" / "exceptions.yaml").unlink()
    (_sources(project) / f"{SIGNAL}.txt").unlink()
    capsys.readouterr()
    assert main(["checker", "build", str(project), "--all"]) == 2
    said = capsys.readouterr().err
    assert "no co-author's checker page is written: 1 cited work(s)" in said, said
    assert (f"  @{SIGNAL} (nothing stored; save its PDF as literature/sources/{SIGNAL}.pdf): "
            "no DOI in literature/references.bib") in said, said  # fmt: skip
    assert "literature/exceptions.yaml" in said and "sync-sources" in said
    assert not _pages(project)


def test_the_name_to_save_a_pdf_under_is_the_one_sync_sources_files_it_by(
    project: Path, capsys
) -> None:
    """Round 1 of #1051: the refusal said `<key>.pdf` where main gave the name a file can
    hold, which differs for a key with a colon."""
    from manuscript_guard.cli import main
    from manuscript_guard.literature.sources import filed_name

    bib = project / "literature" / "references.bib"
    bib.write_text(bib.read_text(encoding="utf-8").replace(SIGNAL, "class:signal2019"), "utf-8")
    for path in (project / "manuscript").rglob("*.md"):
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace(f"@{SIGNAL}", "@class:signal2019"), encoding="utf-8")
    (project / "literature" / "exceptions.yaml").unlink()
    capsys.readouterr()
    assert main(["checker", "build", str(project), "--all"]) == 2
    said = capsys.readouterr().err
    name = filed_name("class:signal2019", ".pdf")
    assert name != "class:signal2019.pdf"
    assert f"save its PDF as literature/sources/{name})" in said, said


def test_citing_the_toolkit_with_no_entry_for_it_still_builds_the_pages(
    project: Path, capsys
) -> None:
    """Round 1 of #1051: `[@manuscript-guard]` with no entry in references.bib, which the
    build adds, was a work with nothing stored that no exception could clear."""
    from manuscript_guard import software
    from manuscript_guard.cli import main

    main_md = project / "manuscript" / "main.md"
    main_md.write_text(main_md.read_text(encoding="utf-8") + NEWLINE
                       + f"The numbers were checked with the toolkit [@{software.KEY}]." + NEWLINE,
                       encoding="utf-8")  # fmt: skip
    bib = (project / "literature" / "references.bib").read_text(encoding="utf-8")
    assert "{" + software.KEY + "," not in bib, "no entry for the toolkit"
    capsys.readouterr()
    assert main(["checker", "build", str(project), "--for", "Ada Example"]) == 0, \
        capsys.readouterr().err  # fmt: skip
    assert _pages(project)


@pytest.mark.parametrize("by", ["", "Claude Code"])
def test_build_writes_no_page_while_an_exception_is_unsigned(
    project: Path, capsys, by: str
) -> None:
    from manuscript_guard.cli import main

    _excepted_as(project, "abstract", by=by)
    capsys.readouterr()
    assert main(["checker", "build", str(project), "--for", "Ada Example"]) == 2
    said = capsys.readouterr().err
    assert f"@{SIGNAL} (only its abstract; its exception does not count yet;" in said, said
    assert not _pages(project)


def test_the_exception_is_shown_with_the_work_and_its_abstract(project: Path) -> None:
    document = produced(project)
    for group in ("claim", "literature"):
        entries = _unstored_of(only(document, group), SIGNAL)
        assert entries
        for entry in entries:
            shown = entry["exception"]
            assert shown["reason"] == "paywalled" and shown["by"] == "Ada Example"
            assert shown["why"].startswith("No author has access to it. Neither author's")
            assert shown["instead"] == "Its abstract stands in, below."
            assert "A signal was detected for the class as a whole" in shown["text"]
            # The abstract keeps its lines, as the file writes them.
            assert NEWLINE in shown["text"]
            assert "why, and what stands in for it, is below" in entry["says"]


def test_an_excerpt_typed_by_the_author_stands_in(project: Path) -> None:
    excerpt = _sources(project) / f"{SIGNAL}.excerpt.txt"
    typed = NEWLINE.join(["Chapter 13, p. 223:", "A signal was detected."])
    excerpt.write_text(typed, encoding="utf-8")
    _excepted_as(project, "excerpt", file=f"sources/{SIGNAL}.excerpt.txt", reason="print-only")
    (entry, *_) = _unstored_of(only(produced(project), "claim"), SIGNAL)
    shown = entry["exception"]
    assert shown["why"].startswith("It exists only in print.")
    words = f"The author's own copy of the cited words (sources/{SIGNAL}.excerpt.txt)"
    assert shown["instead"].startswith(words)
    assert shown["text"] == typed


def test_a_secondary_work_and_nothing_are_said_to_stand_in(project: Path) -> None:
    _excepted_as(project, "secondary", secondary=COHORT, entered_by="Claude Code")
    (entry, *_) = _unstored_of(only(produced(project), "claim"), SIGNAL)
    assert entry["exception"]["instead"].startswith(f"@{COHORT}, which reports it, stands in")
    assert entry["exception"]["entered_by"] == "Claude Code"
    assert "text" not in entry["exception"]
    _excepted_as(project, "nothing", secondary=None)
    (entry, *_) = _unstored_of(only(produced(project), "claim"), SIGNAL)
    assert entry["exception"]["instead"].startswith("Nothing stands in for it")


def test_what_sync_sources_tried_is_shown_beside_the_exception(project: Path) -> None:
    from manuscript_guard.cli import load_project
    from manuscript_guard.literature import copies

    loaded = load_project(project)[0]
    copies.write_record(loaded, copies.read_record(loaded), wanted={
        SIGNAL: {"tried": ["Zotero: no attachment", "Unpaywall: no open copy"],
                 "since": "2026-12-01"}})  # fmt: skip
    (entry, *_) = _unstored_of(only(produced(project), "claim"), SIGNAL)
    assert entry["exception"]["tried"] == ["Zotero: no attachment", "Unpaywall: no open copy"]
    assert entry["exception"]["tried_since"] == "2026-12-01"


def test_an_exception_does_not_change_what_was_answered(project: Path) -> None:
    """The exception is outside the digest: an answer given before it was written, or before
    its note was reworded, still counts."""
    from manuscript_guard.cli import _checking_items, load_project

    before = {str(item["id"]): digest_of(item)
              for item in _checking_items(load_project(project)[0], None).items}  # fmt: skip
    _excepted_as(project, "abstract", note="Reworded: the library cancelled the subscription.")
    after = {str(item["id"]): digest_of(item)
             for item in _checking_items(load_project(project)[0], None).items}  # fmt: skip
    assert before == after


def test_a_copy_the_ledger_names_under_a_name_of_its_own_is_held(project: Path) -> None:
    """Round 1 of #810: a copy counted only under the work's filed name, so a PDF saved by hand
    as "sources/Smith 2020 NEJM.pdf", which the ledger names and G7 reads, was said on the
    value and on every sentence citing the work to be no copy at all."""
    sources = _sources(project)
    (sources / f"{COHORT}.txt").rename(sources / "Cohort 2021 saved by hand.txt")
    _ledger_names(project, COHORT, '"sources/Cohort 2021 saved by hand.txt"')
    document = produced(project)
    assert not _unstored_of(only(document, "literature"), COHORT)
    assert not _unstored_of(only(document, "claim"), COHORT)


@pytest.mark.parametrize("suffix", [".csv", ".bib", ".ris", ".docx"])
def test_a_file_the_ledger_names_that_is_not_the_work_is_no_copy(
    project: Path, suffix: str
) -> None:
    """Round 2 of #810: any file the ledger named counted, a table, a citation file or a Word
    document among them, which G7 reads as no work or not at all (`source-unreadable`)."""
    sources = _sources(project)
    (sources / f"{COHORT}.txt").rename(sources / f"Cohort 2021 table 2{suffix}")
    _ledger_names(project, COHORT, f'"sources/Cohort 2021 table 2{suffix}"')
    entries = _unstored_of(only(produced(project), "claim"), COHORT)
    assert entries and all(entry["state"] == "nothing stored" for entry in entries)


@pytest.mark.parametrize("name", ["Cohort 2021.md", "Cohort 2021 PMC.xml", "Cohort 2021"])
def test_a_file_the_ledger_names_that_g7_reads_as_the_work_is_a_copy(
    project: Path, name: str
) -> None:
    """Round 3 of #810: round 2 kept only .txt, HTML and PDF, so a work's Markdown, its JATS
    XML from PMC or a file with no suffix, each of which G7 reads and holds a quote to
    (`read_source`), was said to be no copy on every item citing it."""
    sources = _sources(project)
    (sources / f"{COHORT}.txt").rename(sources / name)
    _ledger_names(project, COHORT, f'"sources/{name}"')
    assert not _unstored_of(produced(project)["items"], COHORT)


def test_a_table_under_the_works_filed_name_alone_is_no_copy(project: Path) -> None:
    """Round 3 of #810: a file under the filed name counted whatever its kind, so
    `<key>.csv`, a table, was taken for the work's full text."""
    sources = _sources(project)
    (sources / f"{COHORT}.txt").rename(sources / f"{COHORT}.csv")
    entries = _unstored_of(only(produced(project), "claim"), COHORT)
    assert entries and all(entry["state"] == "nothing stored" for entry in entries)


def _second_entry(root: Path, key: str, depth: str) -> None:
    """A second value of the ledger read from the signal's stored file, at `depth`."""
    ledger = root / "literature" / "ledger.yaml"
    ledger.write_text(ledger.read_text(encoding="utf-8") + (
        f"\n  - key: background.{key}\n    value: 3.2\n    display: \"3.2\"\n"
        f"    citekey: {SIGNAL}\n    depth: {depth}\n"
        f"    source_file: sources/{SIGNAL}.txt\n    locator: \"Abstract, Results\"\n"
        "    quote: \"A signal was detected for the class as a whole (ROR 2.6, 95% CI "
        "2.1-3.2).\"\n"), encoding="utf-8")  # fmt: skip


def test_a_file_one_entry_reads_from_the_full_text_is_a_copy(project: Path) -> None:
    """The abstract rule is of every entry naming a file: one entry at `full-text` beside the
    example's at `abstract-only`, both naming the signal's file, makes it the full text."""
    _second_entry(project, "class_ror_upper", "full-text")
    assert not _unstored_of(produced(project)["items"], SIGNAL)


def test_a_file_every_entry_reads_from_the_abstract_is_the_abstract(project: Path) -> None:
    _second_entry(project, "class_ror_upper", "abstract-only")
    entries = _unstored_of(only(produced(project), "claim"), SIGNAL)
    assert entries and all(entry["state"] == "only its abstract" for entry in entries)


def test_a_copy_away_the_ledger_reads_as_an_abstract_is_only_the_abstract(project: Path) -> None:
    """The kept-away branch of the abstract rule: the signal's copy, recorded and kept out of
    git, is the file the ledger reads at `depth: abstract-only`, so it is not a copy of the
    work kept elsewhere."""
    from kept_away import keep_away

    keep_away(project, f"{SIGNAL}.txt", SIGNAL)
    entries = _unstored_of(only(produced(project), "claim"), SIGNAL)
    assert entries and all(entry["state"] == "only its abstract" for entry in entries)
    assert f"Only the abstract of @{SIGNAL} ({SIGNAL}.txt) is recorded" in entries[0]["says"]
    assert "not on the computer that built this page" in entries[0]["says"]


def test_a_table_recorded_away_is_no_copy_kept_elsewhere(project: Path) -> None:
    """Round 4 of #810: the kind rule holds of a copy recorded away too. The record listing a
    `<key>.csv` kept out of git, and nothing else of the work, is no copy on another computer."""
    from kept_away import keep_away

    (_sources(project) / f"{COHORT}.txt").unlink()
    keep_away(project, f"{COHORT}.csv", COHORT)
    entries = _unstored_of(only(produced(project), "claim"), COHORT)
    assert entries and all(entry["state"] == "nothing stored" for entry in entries)


def test_the_depth_is_the_ledgers_and_not_the_files(project: Path) -> None:
    """Known gaps: a full text saved over the file the ledger still reads at `depth:
    abstract-only` is said to be only its abstract, until the entry's depth is changed."""
    path = _sources(project) / f"{SIGNAL}.txt"
    path.write_text(path.read_text(encoding="utf-8") + "\nIntroduction\n" + "Methods. " * 400,
                    encoding="utf-8")  # fmt: skip
    entries = _unstored_of(only(produced(project), "claim"), SIGNAL)
    assert entries and all(entry["state"] == "only its abstract" for entry in entries)
    _all_full_text(project)
    assert not _unstored_of(produced(project)["items"], SIGNAL)


def test_a_source_file_is_read_as_g7_reads_it_with_its_spaces_taken_off(project: Path) -> None:
    """Round 2 of #810: G7 takes the spaces off a ledger's `source_file` before it finds the
    file, and the page did not, so a copy G7 read was said here to be missing."""
    sources = _sources(project)
    (sources / f"{COHORT}.txt").rename(sources / "Cohort 2021 saved by hand.txt")
    _ledger_names(project, COHORT, '" sources/Cohort 2021 saved by hand.txt "')
    assert not _unstored_of(only(produced(project), "claim"), COHORT)


def test_a_copy_the_record_lists_for_the_work_is_held(project: Path) -> None:
    from kept_away import record

    # The record's names are of letters, digits, `_`, `.` and `-` (its schema).
    sources = _sources(project)
    (sources / f"{COHORT}.txt").rename(sources / "Cohort_2021_saved_by_hand.txt")
    record(project, "Cohort_2021_saved_by_hand.txt", COHORT)
    document = produced(project)
    assert not _unstored_of(only(document, "claim"), COHORT)
    assert not _unstored_of(only(document, "literature"), COHORT)


def test_an_abstract_kept_out_of_git_is_only_the_abstract(project: Path) -> None:
    """Round 1 of #810: an abstract was the only copy recorded away, and the page said a copy
    of the work was recorded elsewhere."""
    from kept_away import keep_away

    sources = _sources(project)
    (sources / f"{SIGNAL}.txt").rename(sources / f"{SIGNAL}.abstract.txt")
    keep_away(project, f"{SIGNAL}.abstract.txt", SIGNAL)
    entries = _unstored_of(only(produced(project), "claim"), SIGNAL)
    assert entries and all(entry["state"] == "only its abstract" for entry in entries)
    assert f"Only the abstract of @{SIGNAL}" in entries[0]["says"]
    assert "not on the computer that built this page" in entries[0]["says"]


def _items(*entries: list[dict]):
    from types import SimpleNamespace

    return SimpleNamespace(
        groups=[{"id": "claim", "title": "Cited statements"}],
        items=[{"id": f"c{n}", "group": "claim", "unstored": one} for n, one in enumerate(entries)],
    )


def test_build_counts_an_item_citing_two_missing_works_once() -> None:
    """Round 1 of #810: the count was of the works said, not of the items."""
    from manuscript_guard.checking.produce import NOTHING_STORED, unstored_lines

    two = [{"key": "a2020", "state": NOTHING_STORED, "says": "."},
           {"key": "b2021", "state": NOTHING_STORED, "says": "."}]  # fmt: skip
    lines = unstored_lines(_items(two))
    assert lines[0].startswith("1 item(s) on the page cite"), lines


def test_a_key_a_file_name_cannot_hold_is_named_as_its_copy_is_filed() -> None:
    """Round 1 of #810: the author was told to save `<key>.pdf`, and a copy is found only under
    the key with each character outside [A-Za-z0-9_.-] written `_`."""
    from manuscript_guard.checking.produce import NOTHING_STORED, _unstored, unstored_lines

    (entry,) = _unstored(lambda key: (NOTHING_STORED, f"No copy of @{key}"), ["smith:2020"], set())
    assert "literature/sources/smith_2020.pdf" in entry["says"]
    assert "smith:2020.pdf" not in entry["says"]
    listed = "\n".join(unstored_lines(_items([entry])))
    assert "literature/sources/smith_2020.pdf" in listed and "<key>" not in listed


def test_the_page_shows_what_it_says_of_a_missing_copy_escaped() -> None:
    from manuscript_guard.checking.bundle import TEMPLATE

    page = TEMPLATE.read_text(encoding="utf-8")
    assert "(it.unstored || [])" in page
    assert "esc(u.says)" in page and "esc(u.state)" in page


def test_a_cited_sentence_reaches_the_co_author_without_its_bindings(project: Path) -> None:
    """A binding is markup. The claim is what the sentence says, and a `{{results.x}}` in front
    of a reader is a question about the toolkit instead of about the paper."""
    claims = only(produced(project), "claim")
    assert claims
    for item in claims:
        assert "{{" not in item["title"]
        for sentence in item["sentences"]:
            assert "{{" not in sentence["text"]


def test_an_authors_degrees_and_roles_are_words_not_a_list(project: Path) -> None:
    item = next(i for i in only(produced(project), "author") if i["title"] == "Ada Example")
    facts = {label: value for label, value in item["facts"]}
    assert facts["Degrees"] == "PharmD, MSc"
    assert facts["Corresponding author"] == "yes"
    assert facts["CRediT roles"].startswith("Conceptualization, Formal analysis")


def test_an_author_sees_their_affiliation_and_not_its_id(project: Path) -> None:
    item = next(i for i in only(produced(project), "author") if i["title"] == "Ada Example")
    affiliations = [value for label, value in item["facts"] if label == "Affiliation"]
    assert affiliations == [
        "Department of Clinical Pharmacology, Example University Graduate School of Medicine, "
        "Springfield, Japan"
    ]


def test_a_reference_whose_copy_is_kept_out_of_git_says_it_is_recorded(project: Path) -> None:
    from kept_away import keep_away

    from manuscript_guard.checking.produce import _reference_items
    from manuscript_guard.contracts import load_namespace, load_project

    keep_away(project, "fictionalHepaticCohort2021.txt", "fictionalHepaticCohort2021")
    loaded, _ = load_project(project)
    _namespace, _results, literature, _report = load_namespace(loaded)
    item = next(i for i in _reference_items(loaded, literature)
                if i["title"].startswith("fictionalHepaticCohort2021"))  # fmt: skip
    rows = dict(item["evidence"][0]["rows"])
    assert "none in the project" not in rows["Stored copy"]
    assert "fictionalHepaticCohort2021.txt" in rows["Stored copy"]
    assert "not on this computer" in rows["Stored copy"]


def test_a_reference_carries_its_journal_and_date_in_either_bib_dialect(project: Path) -> None:
    """Better BibTeX writes biblatex (`journaltitle`, `date`); a hand-kept file is often plain
    BibTeX (`journal`, `year`). A reference shown with neither cannot be checked."""
    from manuscript_guard.checking.produce import (
        REFERENCE_FIELDS,
        _bib_records,
        _rows_for,
    )
    from manuscript_guard.cli import load_project

    (project / "literature" / "references.bib").write_text(
        "@article{bibtex2019,\n"
        "  author = {Plain, Bib},\n"
        "  title = {A paper in the older dialect},\n"
        "  journal = {Journal of Older Dialects},\n"
        "  year = {2019},\n"
        "}\n\n"
        "@article{biblatex2021,\n"
        "  author = {Bib, Latex},\n"
        "  title = {A paper in the newer dialect},\n"
        "  journaltitle = {Journal of Newer Dialects},\n"
        "  date = {2021-06},\n"
        "}\n",
        encoding="utf-8",
    )
    loaded, _ = load_project(project)
    records = _bib_records(loaded)
    for key, journal, date in (
        ("bibtex2019", "Journal of Older Dialects", "2019"),
        ("biblatex2021", "Journal of Newer Dialects", "2021-06"),
    ):
        rows = {label: value for label, value in _rows_for(records[key], REFERENCE_FIELDS)}
        assert rows["Journal"] == journal
        assert rows["Date"] == date


def test_a_co_author_is_shown_a_reference_s_type_field_before_its_entry_type(
    project: Path,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A reference's identifiers are checked for their
    form, not for what they name"): a field named `type` is kept beside the entry's own
    type, and the co-author is shown the field where there is one."""
    from manuscript_guard.checking.produce import REFERENCE_FIELDS, _bib_records, _rows_for
    from manuscript_guard.cli import load_project

    (project / "literature" / "references.bib").write_text(
        "@thesis{typed2019,\n  type = {phdthesis},\n  author = {A, B},\n  title = {T},\n"
        "  year = {2019},\n}\n\n@thesis{plain2019,\n  author = {A, B},\n  title = {T},\n"
        "  year = {2019},\n}\n",
        encoding="utf-8",
    )
    records = _bib_records(load_project(project)[0])
    kinds = [dict(_rows_for(records[key], REFERENCE_FIELDS)).get("Kind of record")
             for key in ("typed2019", "plain2019")]  # fmt: skip
    assert kinds == ["phdthesis", "thesis"]


def test_an_item_keeps_its_identifier_across_runs(project: Path) -> None:
    """An answer is recorded against an id. If the id moved between builds, a co-author's "yes"
    would attach to nothing, so nothing here may depend on a clock or on a hash seed."""
    first = {item["id"] for item in produced(project)["items"]}
    second = {item["id"] for item in produced(project)["items"]}
    assert first == second


def test_a_claim_keeps_its_identifier_when_a_bound_value_changes(project: Path) -> None:
    """The question put to a co-author is whether the cited paper says what the sentence says.
    Re-running the analysis does not change that question, so it does not reopen the answer."""
    before = {item["id"] for item in only(produced(project), "claim")}
    ledger = project / "literature" / "ledger.yaml"
    text = ledger.read_text(encoding="utf-8")
    # Value and display together: a display that disagrees with its value is a finding of its
    # own, which `produce` now reports rather than swallowing.
    assert 'display: "14"' in text and "value: 14.0" in text
    ledger.write_text(
        text.replace('display: "14"', 'display: "15"').replace("value: 14.0", "value: 15.0"),
        encoding="utf-8",
    )
    assert {item["id"] for item in only(produced(project), "claim")} == before


def test_a_long_title_says_where_it_was_cut(project: Path) -> None:
    items = produced(project)["items"]
    for item in items:
        assert len(item["title"]) <= 110
    assert [item for item in items if item["title"].endswith("…")], (
        "the example has sentences past 110 characters, and a title cut mid-word reads as a typo"
    )


def test_a_projects_own_items_come_first_and_win_a_shared_id() -> None:
    from manuscript_guard.checking.produce import merge

    mine = {
        "schema": "manuscript-guard/checking/1",
        "title": "the project's own",
        "groups": [{"id": "table", "title": "Transcribed", "ask": "Does row 14 say this?"}],
        "items": [
            {"id": "shared", "group": "table", "title": "the project's version"},
            {"id": "table-1", "group": "table", "title": "a number from a workbook"},
        ],
    }
    theirs = {
        "schema": "manuscript-guard/checking/1",
        "title": "the toolkit's",
        "groups": [{"id": "literature", "title": "Numbers", "ask": "Does the source say this?"}],
        "items": [
            {"id": "shared", "group": "literature", "title": "the toolkit's version"},
            {"id": "lit-1", "group": "literature", "title": "a value from the ledger"},
        ],
    }
    merged, skipped = merge(theirs, mine)
    assert skipped == {}  # the project filled no group the toolkit produces
    assert merged["title"] == "the project's own"
    assert [group["id"] for group in merged["groups"]] == ["table", "literature"]
    assert [item["id"] for item in merged["items"]] == ["shared", "table-1", "lit-1"]
    shared = next(item for item in merged["items"] if item["id"] == "shared")
    assert shared["title"] == "the project's version"


def test_a_group_the_project_fills_takes_none_of_the_toolkits() -> None:
    """Found on the paper this was built for: its own items file fills four of the groups the
    toolkit also produces, with each value traced to a row of a source document. The two
    producers key their ids on different things, so the same value gets two ids, nothing
    deduplicates, and a co-author is asked about it twice. A group is therefore taken whole."""
    from manuscript_guard.checking.produce import merge

    theirs = {
        "schema": "manuscript-guard/checking/1",
        "title": "the toolkit's",
        "groups": [
            {"id": "literature", "title": "Numbers", "ask": "Does the source say this?"},
            {"id": "author", "title": "Authors", "ask": "Is this right?"},
        ],
        "items": [
            {"id": "lit-a", "group": "literature", "title": "a value the toolkit found"},
            {"id": "lit-b", "group": "literature", "title": "another"},
            {"id": "author-a", "group": "author", "title": "a person"},
        ],
    }
    merged, skipped = merge(
        theirs,
        {
            "schema": "manuscript-guard/checking/1",
            "title": "the project's own",
            "groups": [{"id": "literature", "title": "Numbers", "ask": "Does it say this?"}],
            # One item in that group, traced to a row only the project knows.
            "items": [{"id": "mine", "group": "literature", "title": "row 14 of table 3"}],
        },
    )
    assert [item["id"] for item in merged["items"]] == ["mine", "author-a"]
    assert skipped == {"literature": 2}, "both of the toolkit's literature items, and counted"


def test_an_item_in_a_group_nothing_declares_is_not_sent() -> None:
    """A group is how the page asks its question, so an item in none has no question to put.
    The same with and without a project's own file: a producer that forgot to declare a group
    should not have it slip through on the projects that contribute nothing."""
    from manuscript_guard.checking.produce import merge

    theirs = {
        "schema": "manuscript-guard/checking/1",
        "title": "the toolkit's",
        "groups": [{"id": "literature", "title": "Numbers", "ask": "Does the source say this?"}],
        "items": [
            {"id": "lit-1", "group": "literature", "title": "a value"},
            {"id": "orphan", "group": "undeclared", "title": "no group asks about this"},
        ],
    }
    alone, _ = merge(theirs, None)
    assert [item["id"] for item in alone["items"]] == ["lit-1"]
    with_mine, _ = merge(
        theirs,
        {
            "schema": "manuscript-guard/checking/1",
            "title": "the project's own",
            "groups": [{"id": "table", "title": "Transcribed", "ask": "Does row 14 say this?"}],
            "items": [{"id": "mine", "group": "table", "title": "a number from a workbook"}],
        },
    )
    assert [item["id"] for item in with_mine["items"]] == ["mine", "lit-1"]


def test_a_project_with_nothing_to_check_is_told_so_in_words(project: Path) -> None:
    """The schema's own refusal here is "items: [] should be non-empty", about a file the author
    never wrote. An author early enough in a paper to have nothing to send should be told what
    was looked at, not shown a rule."""
    from manuscript_guard.checking.items import ItemsError
    from manuscript_guard.cli import _checking_items, load_project

    (project / "literature" / "ledger.yaml").write_text(
        "schema: manuscript-guard/ledger/1\nentries: []\n", encoding="utf-8"
    )
    (project / "literature" / "attested.yaml").unlink()
    (project / "literature" / "references.bib").write_text("", encoding="utf-8")
    (project / "authors.yaml").write_text(
        "schema: manuscript-guard/authors/1\naffiliations: []\nauthors: []\n", encoding="utf-8"
    )
    for page in (project / "manuscript").rglob("*.md"):
        page.write_text("# Introduction\n\nNothing cited here yet.\n", encoding="utf-8")

    loaded, _ = load_project(project)
    with pytest.raises(ItemsError) as refused:
        _checking_items(loaded, None)
    said = str(refused.value)
    assert "nothing to check yet" in said
    assert "ledger.yaml" in said and "authors.yaml" in said
    assert "non-empty" not in said


def test_a_reference_is_shown_without_its_tex(project: Path) -> None:
    """`pages = {425--440}` is a page range, and `425--440` in front of a co-author reads as a
    mistake in the paper. A DOI is left alone: a few really do carry a double hyphen."""
    from manuscript_guard.checking.produce import (
        REFERENCE_FIELDS,
        _records_read_here,
        _rows_for,
    )

    bib = project / "literature" / "references.bib"
    bib.write_text(
        "@article{dashes2019,\n"
        "  author = {Writer, Some},\n"
        "  title = {Hepatic injury, 2010--2019},\n"
        "  journal = {Research \\& Practice},\n"
        "  pages = {425--440},\n"
        "  doi = {10.1234/some--journal.2019},\n"
        "  year = {2019},\n"
        "}\n",
        encoding="utf-8",
    )
    # The fallback reader by name. With pandoc on the path the entry is parsed instead, and
    # pandoc writes that page range with a plain hyphen; both identify the same pages.
    rows = {
        label: value
        for label, value in _rows_for(_records_read_here(bib)["dashes2019"], REFERENCE_FIELDS)
    }
    assert rows["Pages"] == "425–440"
    assert rows["Title"] == "Hepatic injury, 2010–2019"
    assert rows["Journal"] == "Research & Practice"
    assert rows["DOI"] == "10.1234/some--journal.2019"


def test_an_equals_sign_inside_a_value_does_not_become_a_field(project: Path) -> None:
    """Found on a real bibliography. Looking for `name =` anywhere in an entry finds one inside
    a value: four entries in fifty-eight gained a field no line of the file declares — `tstat`
    from a URL's query string, `n` from "(n = 866)" in an abstract, `given` and `family` from a
    biblatex extended name. The one that matters is a URL carrying `&title=`, which replaced the
    entry's real title with a fragment of a link, and a co-author would have been shown that as
    the thing to check."""
    from manuscript_guard.checking.produce import (
        REFERENCE_FIELDS,
        _bib_records,
        _rows_for,
    )
    from manuscript_guard.cli import load_project

    (project / "literature" / "references.bib").write_text(
        "@article{query2019,\n"
        "  author = {Writer, Some},\n"
        "  title = {The real title},\n"
        "  url = {https://example.invalid/down.asp?id=22862&title=Not+The+Title},\n"
        "  abstract = {A study of 866 people (n = 866) and what they did.},\n"
        "  year = {2019},\n"
        "}\n",
        encoding="utf-8",
    )
    loaded, _ = load_project(project)
    record = _bib_records(loaded)["query2019"]
    assert record["title"] == "The real title"
    assert record["url"].endswith("title=Not+The+Title")
    assert "id" not in record and "n" not in record
    rows = {label: value for label, value in _rows_for(record, REFERENCE_FIELDS)}
    assert rows["Title"] == "The real title"


def test_a_value_that_holds_commas_in_braces_stays_one_field(project: Path) -> None:
    """A biblatex extended name puts commas inside the author's braces. Cutting the entry at
    every comma would make four fields of one author."""
    from manuscript_guard.checking.produce import _records_read_here

    bib = project / "literature" / "references.bib"
    bib.write_text(
        "@article{extended2026,\n"
        "  title = {A paper},\n"
        "  author = {Low, Lambert and family=Eijk, given=Yvette, prefix=van der, "
        "useprefix=true and See, Kay Choong},\n"
        "  date = {2026-02-02},\n"
        "}\n",
        encoding="utf-8",
    )
    # The fallback reader, which shows the field as the file writes it. pandoc reads that
    # extended name into "van der Eijk, Yvette", which is better and is what a project with
    # pandoc gets; what this holds is that neither reader makes four fields of one author.
    record = _records_read_here(bib)["extended2026"]
    assert record["author"].startswith("Low, Lambert and family=Eijk")
    assert record["author"].endswith("See, Kay Choong")
    assert record["date"] == "2026-02-02"
    assert "given" not in record and "prefix" not in record


def test_a_project_with_its_own_items_file_builds(project: Path) -> None:
    """The path every real project takes, and the one the other tests missed. Reading the
    project's file through `load_items` returned items carrying the `digest` it adds, and the
    schema allows no property it does not know — so every project that had an items file of its
    own, the only ones with anything to merge, was refused item by item."""
    import json

    from manuscript_guard.cli import _checking_items, load_project

    (project / "checks").mkdir(exist_ok=True)
    (project / "checks" / "items.json").write_text(
        json.dumps(
            {
                "schema": "manuscript-guard/checking/1",
                "title": "this project's own",
                "groups": [
                    {"id": "official", "title": "Numbers from official tables",
                     "ask": "Does the table say this?", "seconds": 30}
                ],
                "items": [
                    {
                        "id": "official-1",
                        "group": "official",
                        "title": "41 200 exposed patients",
                        "facts": [["Row", "14"]],
                        "evidence": [{"kind": "facts", "caption": "table 3",
                                      "rows": [["Row 14", "41 200"]]}],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    loaded, _ = load_project(project)
    items = _checking_items(loaded, None)

    assert items.title == "this project's own"
    assert [item["id"] for item in items.items][0] == "official-1", "the project's go first"
    assert all(item.get("digest") for item in items.items), "every item is digested once"
    groups = [group["id"] for group in items.groups]
    assert groups[0] == "official"
    # The toolkit's groups follow, and its items in them are kept: this project filled none.
    assert {"literature", "claim", "reference", "author"} <= set(groups)
    assert len(items.items) > 1


def test_a_project_items_file_with_the_wrong_schema_is_refused(project: Path) -> None:
    """The merged document carries the toolkit's own schema key, so a wrong one in the project's
    file has to be caught before the merge or it passes unremarked."""
    import json

    from manuscript_guard.checking.items import ItemsError
    from manuscript_guard.cli import _checking_items, load_project

    (project / "checks").mkdir(exist_ok=True)
    (project / "checks" / "items.json").write_text(
        json.dumps({"schema": "something/else/1", "groups": [], "items": []}), encoding="utf-8"
    )
    loaded, _ = load_project(project)
    with pytest.raises(ItemsError, match="schema is 'something/else/1'"):
        _checking_items(loaded, None)


# --------------------------------------------------------- what round 1 of #221 found, held
#
# Three of its six blocking findings said the same thing: the promise that an answer cannot
# outlive the text it was about held once, at import, and nowhere else. These are the tests
# that would have caught each one.


def test_an_answer_stops_counting_when_its_item_changes(tmp_path: Path) -> None:
    """`status` compared no digest at all: it marked an item answered if any decision carried
    its id. So editing a value the day after a round came back left every item reading as
    answered by everybody, which is the opposite of what the digest is for."""
    path = write_items(tmp_path)
    items = load_items(tmp_path, path)
    answers = tmp_path / "answers.json"
    answers.write_text(
        json.dumps(answers_for(items, by="Ada Example", statuses={"lit-1": "ok", "claim-1": "ok"})),
        encoding="utf-8",
    )
    import_answers(tmp_path, answers, items)
    assert status(tmp_path, items).outstanding == 0

    document = json.loads(path.read_text(encoding="utf-8"))
    document["items"][0]["title"] = "the value, rewritten after they looked"
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    moved = load_items(tmp_path, path)

    standing = status(tmp_path, moved)
    assert standing.outstanding == 1, "the changed item is outstanding again"
    assert [d.id for d in standing.stale] == ["lit-1"]
    assert standing.by_person["Ada Example"] == {"ok": 1}, "only the answer that still stands"


def test_an_unsure_leaves_the_item_outstanding(tmp_path: Path) -> None:
    """The skill and `store.py`'s own comment both say an "unsure" keeps the item outstanding for
    someone else. `status` counted it answered and closed the item."""
    path = write_items(tmp_path)
    items = load_items(tmp_path, path)
    answers = tmp_path / "answers.json"
    answers.write_text(
        json.dumps(
            answers_for(items, by="Ada Example", statuses={"lit-1": "unsure", "claim-1": "ok"})
        ),
        encoding="utf-8",
    )
    import_answers(tmp_path, answers, items)

    standing = status(tmp_path, items)
    assert standing.outstanding == 1, "the one they could not settle"
    assert standing.by_person["Ada Example"] == {"unsure": 1, "ok": 1}, "both are still recorded"


def test_a_decision_about_an_item_that_is_gone_is_reported_not_counted(tmp_path: Path) -> None:
    path = write_items(tmp_path)
    items = load_items(tmp_path, path)
    answers = tmp_path / "answers.json"
    answers.write_text(
        json.dumps(answers_for(items, by="Ada Example", statuses={"lit-1": "ok", "claim-1": "ok"})),
        encoding="utf-8",
    )
    import_answers(tmp_path, answers, items)

    document = json.loads(path.read_text(encoding="utf-8"))
    document["items"] = [item for item in document["items"] if item["id"] != "lit-1"]
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    fewer = load_items(tmp_path, path)

    standing = status(tmp_path, fewer)
    assert [d.id for d in standing.orphaned] == ["lit-1"]
    assert standing.outstanding == 0, "what is left was answered"


def test_the_digest_covers_the_words_of_the_evidence(tmp_path: Path) -> None:
    """The literature group asks "Does the quoted passage say this number?" — so the passage is
    the question, and it was not in the digest. A quote replaced between build and import left a
    co-author's "yes" recorded against a sentence they never read."""
    item = {
        "id": "a", "group": "g", "title": "t",
        "evidence": [{"kind": "quote", "caption": "a source, p. 1", "text": "the passage"}],
    }
    before = digest_of(item)
    reworded = {**item, "evidence": [{**item["evidence"][0], "text": "another passage"}]}
    assert digest_of(reworded) != before, "the words of the evidence are in it"

    recaptioned = {**item, "evidence": [{**item["evidence"][0], "caption": "a source, p. 2"}]}
    assert digest_of(recaptioned) != before, "so is what it is said to be"

    # Still out, by the argument that held for the image: how it was drawn, and where to look.
    marked = {**item, "evidence": [{**item["evidence"][0], "mark": ["passage"]}]}
    assert digest_of(marked) == before
    table = {"id": "b", "group": "g", "title": "t",
             "evidence": [{"kind": "table", "grid": [["14"]], "target": [0, 0]}]}
    moved_outline = {**table, "evidence": [{**table["evidence"][0], "target": [0, 1]}]}
    assert digest_of(moved_outline) == digest_of(table)
    other_cell = {**table, "evidence": [{**table["evidence"][0], "grid": [["41"]]}]}
    assert digest_of(other_cell) != digest_of(table)


def test_a_paragraph_added_above_keeps_every_claim_answer(project: Path) -> None:
    """The case DESIGN.md said had been removed. It was removed from the digest and left in the
    claim's id, so one paragraph added to the Introduction threw away every claim answer below
    it, each refused with a line naming twelve hex characters."""
    before = {item["id"] for item in only(produced(project), "claim")}
    assert before

    main = project / "manuscript" / "main.md"
    text = main.read_text(encoding="utf-8")
    at = text.index("# Introduction") + len("# Introduction")
    main.write_text(
        text[:at] + "\n\nThis paragraph cites nothing and moves every line below it.\n" + text[at:],
        encoding="utf-8",
    )
    assert {item["id"] for item in only(produced(project), "claim")} == before


def test_a_citation_after_an_abbreviation_keeps_its_sentence(project: Path) -> None:
    """"described by Okada et al. [@key]." was cut at the stop in "al.", so the item a co-author
    was asked about read "[@key]." and the half carrying the claim was on no item at all."""
    main = project / "manuscript" / "main.md"
    main.write_text(
        main.read_text(encoding="utf-8")
        + "\n\nThe association was first described by Okada et al. "
        "[@fictionalClassSignal2019]. A later study agreed.\n",
        encoding="utf-8",
    )
    titles = [item["title"] for item in only(produced(project), "claim")]
    assert any(title.startswith("The association was first described by Okada et al.")
               for title in titles), titles
    assert not any(title.startswith("[@") for title in titles), "no item is only a citation"


def test_a_narrative_citation_that_ends_a_sentence_is_offered(project: Path) -> None:
    """The key carried the full stop, so it matched nothing the toolkit knew and the sentence was
    on no item. `zotero/citations.py` strips it; this now does the same."""
    main = project / "manuscript" / "main.md"
    main.write_text(
        main.read_text(encoding="utf-8")
        + "\n\nA later cohort reached the same conclusion as @fictionalHepaticCohort2021.\n",
        encoding="utf-8",
    )
    titles = [item["title"] for item in only(produced(project), "claim")]
    assert any("reached the same conclusion" in title for title in titles), titles


def test_a_binding_written_with_spaces_is_found(project: Path) -> None:
    """`{{ lit.x }}` is a binding to the renderer, which prints its value. An exact-string search
    missed it, so that value reached a co-author with no sentence at all."""
    main = project / "manuscript" / "main.md"
    text = main.read_text(encoding="utf-8")
    assert "{{lit.background.class_ror}}" in text
    main.write_text(
        text.replace("{{lit.background.class_ror}}", "{{ lit.background.class_ror }}"),
        encoding="utf-8",
    )
    item = next(i for i in only(produced(project), "literature") if "class_ror" in i["title"])
    assert item["sentences"], "the sentence that uses it"


def test_a_commented_out_sentence_is_not_offered_as_a_claim(project: Path) -> None:
    """A sentence a draft has commented out is not a sentence of the paper, and a co-author asked
    to check one has been asked about nothing."""
    main = project / "manuscript" / "main.md"
    main.write_text(
        main.read_text(encoding="utf-8")
        + "\n\n<!-- Dropped from this draft: the risk doubles in adults over 65 "
        "[@fictionalClassSignal2019]. -->\n",
        encoding="utf-8",
    )
    titles = [item["title"] for item in only(produced(project), "claim")]
    assert not any("Dropped from this draft" in title for title in titles), titles
    assert not any("risk doubles" in title for title in titles), titles


def test_a_cited_sentence_in_a_fence_or_the_front_matter_is_offered(project: Path) -> None:
    """A known gap (DESIGN.md, Known gaps, "Only comments are left out of the sentences"): a
    commented-out sentence is not offered, and one in a fenced code block or in the front
    matter is, if it cites something."""
    main = project / "manuscript" / "main.md"
    text = main.read_text(encoding="utf-8")
    assert text.startswith("---\ntitle: ") and "\n---\n\n# Abstract" in text
    main.write_text(
        text.replace("\n---\n\n# Abstract", "\nsubtitle: \"A signal was first reported by Okada "
                     "et al. [@fictionalClassSignal2019].\"\n---\n\n# Abstract", 1)
        + "\n\n```\nThe risk triples in children [@fictionalClassSignal2019].\n```\n"
        "\n<!-- The risk doubles in adults [@fictionalClassSignal2019]. -->\n",
        encoding="utf-8",
    )  # fmt: skip
    sentences = [item["sentences"][0]["text"] for item in only(produced(project), "claim")]
    assert any(sentence.startswith("--- title: ") and "subtitle: \"A signal was first "
               "reported by Okada et al. [@fictionalClassSignal2019].\" ---" in sentence
               for sentence in sentences), sentences  # fmt: skip
    assert "``` The risk triples in children [@fictionalClassSignal2019]. ```" in sentences
    assert not any("risk doubles" in sentence for sentence in sentences), sentences


def test_a_ledger_entry_that_cannot_be_read_is_reported(project: Path) -> None:
    """One entry failing its schema is left out of the round, and said: it used to be left out
    in silence, a page with two items instead of a hundred and thirty, and three ordinary
    lines of output. It took every value of its file with it, until the contract left out
    the entry alone (HTA B1)."""
    from manuscript_guard.checking.produce import produce
    from manuscript_guard.cli import load_project

    ledger = project / "literature" / "ledger.yaml"
    text = ledger.read_text(encoding="utf-8")
    assert "depth: full-text" in text
    ledger.write_text(text.replace("depth: full-text", "", 1), encoding="utf-8")

    loaded, _ = load_project(project)
    document, unread = produce(loaded)
    assert unread, "the author is told the ledger could not be read"
    # That entry is gone, and the rest of its file, and `attested.yaml`, are still asked.
    titles = [item["title"] for item in document["items"] if item["group"] == "literature"]
    assert not [title for title in titles if "reported_incidence" in title], titles
    assert [title for title in titles if "lit.background.class_ror" in title], titles


def test_the_page_stamps_an_answer_with_its_offset() -> None:
    """`toISOString()` wrote UTC with no zone, so an answer given at 09:00 in Japan was recorded
    at midnight, on the day before. `web/test/checker.mjs` runs the page in a browser in CI's
    `web` job and does not read the time an answer carries; what is held here is that the call
    is gone and the local stamp is there."""
    from manuscript_guard.checking.bundle import TEMPLATE

    page = TEMPLATE.read_text(encoding="utf-8")
    assert "new Date().toISOString" not in page
    assert "function stamp()" in page and "getTimezoneOffset" in page
    assert "at: stamp()" in page and "saved_on: stamp()" in page


def test_the_page_takes_an_image_only_from_the_builders_own_map() -> None:
    """An `src` on a piece of evidence went into an `img` attribute unescaped, and a remote one
    would have made the page fetch when opened. Nothing in the toolkit writes that field."""
    from manuscript_guard.checking.bundle import TEMPLATE

    page = TEMPLATE.read_text(encoding="utf-8")
    assert "e.src" not in page
    assert '<img src="${esc(src)}"' in page


def test_an_evidence_block_may_not_carry_a_key_the_schema_does_not_know(tmp_path: Path) -> None:
    """An item already refused one; a block did not, so `src` — which the page read — was
    accepted without being declared anywhere, and `row_labels` misspelt was dropped in silence."""
    path = write_items(
        tmp_path,
        items=[
            {
                "id": "x", "group": "literature", "title": "t",
                "evidence": [{"kind": "image", "src": "https://example.invalid/p.png"}],
            }
        ],
    )
    with pytest.raises(ItemsError, match="does not fit the schema"):
        load_items(tmp_path, path)


def test_build_counts_what_has_been_checked_not_only_what_the_file_says(project: Path) -> None:
    """"0 already checked by someone" was printed after a whole round had come back and been
    imported, because this counted only the `already` field a project may write."""
    from manuscript_guard.checking.store import status as standing_of
    from manuscript_guard.cli import _checking_items, load_project

    loaded, _ = load_project(project)
    items = _checking_items(loaded, None)
    answers = project / "answers.json"
    answers.write_text(
        json.dumps(
            {
                "schema": "manuscript-guard/checking-answers/1",
                "by": "Ada Example",
                "answers": [
                    {"id": item["id"], "digest": item["digest"], "status": "ok", "note": ""}
                    for item in items.items[:3]
                ],
            }
        ),
        encoding="utf-8",
    )
    import_answers(project, answers, items)
    assert len(standing_of(project, items).answered) == 3


def test_import_without_the_answers_file_says_so(project: Path) -> None:
    """A forgotten flag reached `Path.read_text` on `None` and gave an AttributeError."""
    from manuscript_guard.cli import main

    assert main(["checker", "import", str(project)]) == 2


def test_a_project_item_without_a_group_is_refused_by_the_schema(project: Path) -> None:
    """The merge reads each item's `id` and `group`, so an item written without one raised a
    KeyError from inside it — the ordinary authoring mistake the schema exists to report."""
    import json

    from manuscript_guard.checking.items import ItemsError
    from manuscript_guard.cli import _checking_items, load_project

    (project / "checks").mkdir(exist_ok=True)
    (project / "checks" / "items.json").write_text(
        json.dumps(
            {
                "schema": "manuscript-guard/checking/1",
                "groups": [{"id": "official", "title": "Tables", "ask": "Does it say this?"}],
                "items": [{"id": "official-1", "title": "a number with no group"}],
            }
        ),
        encoding="utf-8",
    )
    loaded, _ = load_project(project)
    with pytest.raises(ItemsError, match="does not fit the schema"):
        _checking_items(loaded, None)


def test_a_paragraph_that_is_only_a_citation_is_not_asked_about(project: Path) -> None:
    """Found by the generated property, on its first run. The splitter joins a piece with no
    word of its own to the piece before it, but a paragraph has nothing before it — so a
    paragraph that is nothing but a citation came through as a claim item whose whole content
    was that citation, and a co-author would have been asked whether a source supports it."""
    main = project / "manuscript" / "main.md"
    main.write_text(
        main.read_text(encoding="utf-8") + "\n\n[@fictionalClassSignal2019]\n", encoding="utf-8"
    )
    for item in only(produced(project), "claim"):
        assert item["title"].strip() != "[@fictionalClassSignal2019]"
        assert any(character.isalpha() for character in item["title"].replace("@", " "))


# ------------------------------------------------------------------ the second round's fixes


def test_a_reference_is_read_the_same_whether_or_not_pandoc_is_there(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two readers disagreed on 58 of 58 references of a real bibliography, so a page built where
    pandoc was and imported where it was not refused every reference answer with "the item
    changed after it was checked". One reader now, whatever the machine has."""
    from manuscript_guard.cli import _checking_items, load_project

    def references() -> list[tuple[str, str]]:
        items = _checking_items(load_project(project)[0], None).items
        return [(item["id"], item["digest"]) for item in items if item["group"] == "reference"]

    with_pandoc = references()
    monkeypatch.setenv("PATH", "")
    assert references() == with_pandoc and with_pandoc


def test_a_reference_shows_its_particle_and_its_capitals_as_written(project: Path) -> None:
    """pandoc dropped "von" from "von Elm, Erik" and lower-cased an unbraced title, proper nouns
    and all, on a page whose question is whether the reference is right."""
    from manuscript_guard.checking.produce import _bib_records
    from manuscript_guard.cli import load_project

    (project / "literature" / "references.bib").write_text(
        "@article{elm2007,\n"
        "  author = {von Elm, Erik and van der Heijden, Anna},\n"
        "  title = {Aspirin use in Japan and the United States: A study of Parkinson's disease},\n"
        "  journal = {A Journal},\n"
        "  year = {2007},\n"
        "}\n",
        encoding="utf-8",
    )
    record = _bib_records(load_project(project)[0])["elm2007"]
    assert record["author"] == "von Elm, Erik and van der Heijden, Anna"
    assert "Japan and the United States" in record["title"] and "Parkinson's" in record["title"]


@pytest.mark.parametrize(
    ("sentence", "words"),
    [
        ("Reports were sent to the U.S. Food and Drug Administration [@key].", "Reports were sent"),
        ("The codes are listed in Suppl. Table 3 of the protocol [@key].", "The codes are listed"),
        ("Supp. Fig. 2 shows the same trend in older adults [@key].", "Supp. Fig. 2 shows"),
        ("The drug was given b.i.d. for a week in the trial [@key].", "The drug was given"),
        ("Data came from the U.K. registry run by one centre [@key].", "Data came from"),
    ],
)
def test_a_word_with_a_stop_inside_it_never_ends_a_sentence(sentence: str, words: str) -> None:
    """"the U.S. Food and Drug Administration [@key]" was cut after "U.S.", and the item's whole
    text was "Food and Drug Administration [@key]." — the subject of the claim on no item."""
    from manuscript_guard.checking.produce import _split

    pieces = _split(f"An opening sentence here. {sentence} A closing sentence there.")
    assert pieces == ["An opening sentence here.", sentence, "A closing sentence there."]
    assert any(piece.startswith(words) and "[@key]" in piece for piece in pieces)


@pytest.mark.parametrize(
    ("paragraph", "pieces"),
    [
        pytest.param("Rates were 3% and 5% resp. They rose later [@key].",
                     ["Rates were 3% and 5% resp.", "They rose later [@key]."],
                     id="a word the list does not hold"),
        pytest.param("Rates were 3% vs. They rose later [@key].",
                     ["Rates were 3% vs. They rose later [@key]."], id="a word in the list"),
        pytest.param("Described by J. Smith in a trial [@key]. Then more.",
                     ["Described by J. Smith in a trial [@key].", "Then more."],
                     id="a single initial"),
        pytest.param("The effect was small. [@key] A later study agreed.",
                     ["The effect was small.", "[@key] A later study agreed."],
                     id="a citation between two sentences"),
        pytest.param("The effect was small. [@key]", ["The effect was small. [@key]"],
                     id="a citation ending the paragraph"),
    ],
)  # fmt: skip
def test_a_stop_after_a_word_the_list_does_not_hold_ends_a_sentence(
    paragraph: str, pieces: list[str]
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A sentence is split by punctuation, and the list of
    abbreviations is finite"): "resp." is in no list and has no stop inside it, so it ends a
    sentence where "vs." and an initial do not; a citation after a stop goes with the sentence
    after it, and at a paragraph's end is joined to the one before."""
    from manuscript_guard.checking.produce import _split

    assert _split(paragraph) == pieces


@pytest.mark.parametrize(
    ("paragraph", "pieces"),
    [
        pytest.param("We scored the answers. {{method.a}} Then we fitted it.",
                     ["We scored the answers. {{method.a}}", "Then we fitted it."],
                     id="after the stop"),
        pytest.param("We scored the answers.{{method.a}} Then we fitted it.",
                     ["We scored the answers.{{method.a}}", "Then we fitted it."],
                     id="against the stop"),
        pytest.param("We scored the answers. {{ method.a }} {{method.b}} Then we fitted it.",
                     ["We scored the answers. {{ method.a }} {{method.b}}",
                      "Then we fitted it."], id="two, spaced"),
        pytest.param("We scored the answers {{method.a}}. Then we fitted it.",
                     ["We scored the answers {{method.a}}.", "Then we fitted it."],
                     id="before the stop"),
        pytest.param("Okada et al. {{method.a}} [@key] scored the answers. Then we fitted it.",
                     ["Okada et al. {{method.a}} [@key] scored the answers.",
                      "Then we fitted it."], id="after an abbreviation"),
        pytest.param("We scored the answers.{{method.a}}Then we fitted it.",
                     ["We scored the answers.{{method.a}}Then we fitted it."],
                     id="no space either side, as it prints"),
        pytest.param("{{method.a}} We scored the answers.", ["{{method.a}} We scored the answers."],
                     id="opening the paragraph"),
    ],
)  # fmt: skip
def test_an_anchor_is_invisible_to_the_sentence_cut(paragraph: str, pieces: list[str]) -> None:
    """An anchor prints nothing and claims the text before it (methods-writer). The cut read it
    as words: "... the answers. {{method.a}} Then ..." was one sentence, since a stop was
    followed by a brace and not a capital, and a cited sentence's passage went stale."""
    from manuscript_guard.checking.produce import _split

    assert _split(paragraph) == pieces


def test_an_items_file_that_is_a_list_is_refused_in_words(project: Path) -> None:
    """A list of items at the top level, the likeliest file to write by hand, raised an
    AttributeError."""
    from manuscript_guard.cli import _checking_items, load_project

    (project / "checks").mkdir(exist_ok=True)
    (project / "checks" / "items.json").write_text(
        json.dumps([{"id": "x", "group": "literature", "title": "t"}]), encoding="utf-8"
    )
    with pytest.raises(ItemsError, match="the top level is a list"):
        _checking_items(load_project(project)[0], None)
    with pytest.raises(ItemsError, match="the top level is a list"):
        load_items(project)


def test_the_producer_module_is_not_shadowed_by_a_function() -> None:
    """Exported from the package as `produce`, the function made `checking.produce` a function
    and not the module it lives in."""
    import types

    import manuscript_guard.checking as checking

    assert isinstance(checking.produce, types.ModuleType)


def _answered(project: Path, items, by: str, answers: list[dict]) -> None:
    path = project / f"answers-{by.split()[0].lower()}.json"
    path.write_text(
        json.dumps(
            {"schema": "manuscript-guard/checking-answers/1", "by": by, "answers": answers}
        ),
        encoding="utf-8",
    )
    import_answers(project, path, items)


def test_an_answer_whose_sentence_changed_is_named_by_person_and_sentence(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A cited sentence edited after it was answered is a new item with a new id. Its old answer
    was named by twelve hex characters, at import and in `status`."""
    from manuscript_guard.cli import _checking_items, load_project, main

    items = _checking_items(load_project(project)[0], None)
    claim = next(item for item in items.items if item["group"] == "claim")
    _answered(project, items, "Ada Example", [
        {"id": claim["id"], "digest": claim["digest"], "title": claim["title"], "status": "ok"}
    ])
    main_md = project / "manuscript" / "main.md"
    text = main_md.read_text(encoding="utf-8")
    opening = " ".join(claim["sentences"][0]["text"].split()[:4])
    assert text.count(opening) == 1, opening
    main_md.write_text(text.replace(opening, opening + " also", 1), encoding="utf-8")
    capsys.readouterr()
    assert main(["checker", "status", str(project)]) == 0
    said = capsys.readouterr().out
    assert f"Ada Example (claimed) on {claim['title']}" in said, said

    answers = project / "late.json"
    answers.write_text(json.dumps({
        "schema": "manuscript-guard/checking-answers/1", "by": "Bea Example",
        "answers": [{"id": claim["id"], "digest": claim["digest"], "title": claim["title"],
                     "status": "ok"}],
    }), encoding="utf-8")
    capsys.readouterr()
    main(["checker", "import", str(project), "--answers", str(answers)])
    said = capsys.readouterr().out
    assert f"counting for nothing: {claim['title']}" in said and claim["id"] not in said, said


def test_a_disagreement_is_named_by_the_item_and_build_counts_each_item_once(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A disagreement was named by its id; and with every item answered, `build` printed "10
    item(s) to check, 10 already checked", counting the same items twice."""
    from manuscript_guard.cli import _checking_items, load_project, main

    items = _checking_items(load_project(project)[0], None)
    first = items.items[0]
    everything = [
        {"id": item["id"], "digest": item["digest"], "status": "ok"} for item in items.items
    ]
    _answered(project, items, "Ada Example", everything)
    _answered(project, items, "Bea Example", [
        {"id": first["id"], "digest": first["digest"], "status": "wrong", "note": "not in it"}
    ])
    capsys.readouterr()
    assert main(["checker", "status", str(project)]) == 0
    said = capsys.readouterr().out
    assert f"disagreement on {first['title']}:" in said and first["id"] not in said, said

    assert main(["checker", "build", str(project), "--for", "Cy Example"]) == 0
    said = capsys.readouterr().out
    total = len(items.outstanding)
    assert f"{total} item(s) for Cy Example to check, {total} of them already answered" in said


def test_the_page_asks_for_the_reason_keeps_no_focus_and_leaves_modified_keys_alone() -> None:
    """Three ways the page recorded what the co-author did not mean: a note typed after "does not
    match" went into the next item's box; Space or Enter after a click pressed the button again,
    on the next item; and Ctrl+U, the browser's view of the source, recorded "not sure".
    `web/test/checker.mjs` presses the keys in a browser, in CI's `web` job: a note typed into
    the box is the note's, and a key with Ctrl, Alt or Meta records nothing. It clicks no
    answer button and presses no Space or Enter, so what is held here, in pytest, is that each
    guard is in the template."""
    from manuscript_guard.checking.bundle import TEMPLATE

    page = TEMPLATE.read_text(encoding="utf-8")
    assert 'if (status !== "ok" && !note)' in page and '$("note").focus()' in page
    assert "e.currentTarget.blur()" in page
    for button in ("prev", "next"):
        assert f'$("{button}").onclick = pressed(' in page, button
    # The answer buttons are drawn from the item's group, each pressed the same way.
    assert "b.onclick = pressed(() => answer(b.dataset.s))" in page
    assert "if (e.ctrlKey || e.metaKey || e.altKey) return;" in page
    assert "title: it.title" in page


def test_the_highlighter_marks_a_word_inside_an_escape_it_spells() -> None:
    """A known gap (DESIGN.md, Known gaps, "The highlighter can mark inside a character
    reference"): `marks` escapes the text and then marks each word in what it escaped, so a
    word that spells part of an escape, `amp` or `lt`, is marked inside `&amp;` or `&lt;`.
    `web/test/checker.mjs` runs the page in a browser, in CI's `web` job, and does not look at
    what is marked, so what is held is the function as written, and what its steps, taken in
    the same order, make of such a text."""
    from manuscript_guard.checking.bundle import TEMPLATE

    page = TEMPLATE.read_text(encoding="utf-8")
    assert ('const esc = (s) => String(s ?? "").replace(/[&<>"\']/g, (c) =>\n'
            '  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", \'"\': "&quot;", "\'": "&#39;" }[c]));'
            ) in page  # fmt: skip
    assert ("const marks = (text, needles) => {\n"
            "  let out = esc(text);\n"
            "  (needles || []).filter((n) => String(n).length > 1)\n"
            "    .sort((a, b) => b.length - a.length)\n"
            "    .forEach((n) => { out = out.split(esc(n))"
            '.join("<mark>" + esc(n) + "</mark>"); });\n'
            "  return out;\n"
            "};") in page  # fmt: skip

    def esc(text: str) -> str:
        table = {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}
        return "".join(table.get(character, character) for character in text)

    def marks(text: str, needles: list[str]) -> str:
        out = esc(text)
        for needle in sorted((n for n in needles if len(n) > 1), key=len, reverse=True):
            out = out.replace(esc(needle), "<mark>" + esc(needle) + "</mark>")
        return out

    assert marks("Q&A < 5", ["amp", "lt"]) == "Q&<mark>amp</mark>;A &<mark>lt</mark>; 5"
    assert marks("Q&A rose", ["rose"]) == "Q&amp;A <mark>rose</mark>"


# ---------------------------------------------------------------- a page for each author
#
# Task 1, PR 1 (2026-10-28). Each page carries the name and ORCID iD it was built for and a random
# token, and `checks/bundles.csv` keeps the token's digest. An answers file naming a page in the
# register is held to it; one naming none is recorded as claimed. What the token proves is which
# page a file came from, not who answered.


def _page(path: Path) -> dict:
    """What a built page carries, read back out of it."""
    page = path.read_text(encoding="utf-8")
    start = page.index("const BUNDLE = ") + len("const BUNDLE = ")
    return json.loads(page[start : page.index(chr(10), start)].rstrip().rstrip(";"))


def _register(root: Path) -> list[dict]:
    import csv

    with (root / "checks" / "bundles.csv").open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _saved(page: dict, statuses: dict[str, str], **changed) -> dict:
    """The answers file the page writes, as its own `answersFile()` writes it."""
    document = {
        "schema": "manuscript-guard/checking-answers/2",
        "bundle": page["bundle"], "by": page["by"], "built_on": page["built_on"],
        "orcid": page["person"]["orcid"], "token": page["token"], "state": page["state"],
        "answers": [
            {"id": item["id"], "digest": item["digest"], "title": item["title"],
             "status": statuses[item["id"]], "note": "" if statuses[item["id"]] == "ok"
             else "the source says otherwise", "at": "2026-10-28T09:00:00+09:00"}
            for item in page["items"] if item["id"] in statuses
        ],
    }  # fmt: skip
    document.update(changed)
    return document


def _send(root: Path, name: str, document: dict) -> Path:
    path = root / name
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def _rows(root: Path) -> list[str]:
    path = root / "checks" / "decisions.csv"
    return path.read_text(encoding="utf-8").splitlines()[1:] if path.is_file() else []


def test_all_writes_one_page_per_author_each_with_its_own_token(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from manuscript_guard.checking.register import token_sha256
    from manuscript_guard.cli import main

    assert main(["checker", "build", str(project), "--all"]) == 0
    pages = sorted((project / "checks").glob("check-*.html"))
    assert [p.name for p in pages] == ["check-ada-example.html", "check-blaise-sample.html"]
    carried = [_page(p) for p in pages]
    assert [c["person"] for c in carried] == [
        {"name": "Ada Example", "orcid": "0000-0002-1825-0097"},
        {"name": "Blaise Sample", "orcid": "0000-0001-5109-3700"},
    ]
    tokens = [c["token"] for c in carried]
    assert len(set(tokens)) == 2 and all(len(t) == 32 for t in tokens)
    assert len({c["bundle"] for c in carried}) == 2
    # Back to the corresponding author, unless --to says otherwise.
    assert {c["to"] for c in carried} == {"Ada Example"}
    rows = _register(project)
    assert [(r["person"], r["bundle"], r["token_sha256"]) for r in rows] == [
        (c["by"], c["bundle"], token_sha256(c["token"])) for c in carried
    ]
    assert [r["file"] for r in rows] == [f"checks/{p.name}" for p in pages]
    # The register keeps the token's digest and never the token.
    register = (project / "checks" / "bundles.csv").read_text(encoding="utf-8")
    assert not any(token in register for token in tokens)
    assert "Your answers will carry this name." in pages[0].read_text(encoding="utf-8")


def test_all_leaves_out_who_except_names_and_writes_where_o_says(project: Path) -> None:
    from manuscript_guard.cli import main

    folder = project / "round-2"
    assert main(["checker", "build", str(project), "--all", "--except", "Sample",
                 "-o", str(folder)]) == 0  # fmt: skip
    assert [p.name for p in folder.glob("*.html")] == ["check-ada-example.html"]
    assert [r["file"] for r in _register(project)] == ["round-2/check-ada-example.html"]
    assert main(["checker", "build", str(project), "--all", "--except", "Nobody"]) == 2
    assert main(["checker", "build", str(project), "--all", "--for", "Ada Example"]) == 2


def test_a_file_that_does_not_match_its_registered_page_is_refused(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Decision 4 (a): a registered page's file with another token, or another name, is refused
    whole, with the reason, and nothing from any file of the import is recorded."""
    from manuscript_guard.cli import main

    assert main(["checker", "build", str(project), "--all"]) == 0
    ada = _page(project / "checks" / "check-ada-example.html")
    blaise = _page(project / "checks" / "check-blaise-sample.html")
    statuses = {ada["items"][0]["id"]: "ok"}
    good = _send(project, "blaise.json", _saved(blaise, statuses))
    for name, document, why in [
        ("token.json", _saved(ada, statuses, token="0" * 32), "its token is not that page's"),
        ("name.json", _saved(ada, statuses, by="Blaise Sample"), "says it is by Blaise Sample"),
        ("orcid.json", _saved(ada, statuses, orcid="0000-0001-5109-3700"), "ORCID iD"),
        ("none.json", {k: v for k, v in _saved(ada, statuses).items() if k != "token"},
         "its token is not that page's"),
        ("old.json", _saved(ada, statuses, schema="manuscript-guard/checking-answers/1"),
         "that page writes"),
    ]:  # fmt: skip
        capsys.readouterr()
        bad = _send(project, name, document)
        assert main(["checker", "import", str(project), "--answers", str(good), str(bad)]) == 2
        assert why in capsys.readouterr().err, name
        assert _rows(project) == [], name


def test_answers_from_several_pages_come_in_at_once_and_twice_adds_nothing(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from manuscript_guard.cli import main

    assert main(["checker", "build", str(project), "--all"]) == 0
    ada = _page(project / "checks" / "check-ada-example.html")
    blaise = _page(project / "checks" / "check-blaise-sample.html")
    first, second = ada["items"][0]["id"], ada["items"][1]["id"]
    files = [
        str(_send(project, "a.json", _saved(ada, {first: "ok", second: "wrong"}))),
        str(_send(project, "b.json", _saved(blaise, {first: "ok"}))),
    ]
    capsys.readouterr()
    assert main(["checker", "import", str(project), "--answers", *files]) == 0
    said = capsys.readouterr().out
    assert "a.json: 2 decision(s) recorded for Ada Example (from the page built for them)" in said
    assert "b.json: 1 decision(s) recorded for Blaise Sample" in said
    before = _rows(project)
    assert len(before) == 3
    assert main(["checker", "import", str(project), "--answers", *files]) == 0
    assert "2 answer(s) already recorded, not written again" in capsys.readouterr().out
    assert _rows(project) == before
    # A changed answer is a new decision, and the identical one beside it is still skipped.
    changed = _send(project, "a.json", _saved(ada, {first: "ok", second: "ok"}))
    assert main(["checker", "import", str(project), "--answers", str(changed)]) == 0
    assert len(_rows(project)) == 4


def test_a_stale_and_an_unknown_answer_are_recorded_with_their_notes_and_count_for_nothing(
    tmp_path: Path,
) -> None:
    """Decision 3 (a): the digest they saw is written down, the note in it reaches the record,
    and neither answer counts."""
    from manuscript_guard.checking.store import read_decisions

    path = write_items(tmp_path)
    items = load_items(tmp_path, path)
    lit = items.items[0]
    answers = _send(tmp_path, "answers.json", {
        "schema": "manuscript-guard/checking-answers/1", "by": "A Person", "bundle": "old",
        "answers": [
            {"id": "lit-1", "digest": "0123456789abcdef", "status": "wrong",
             "note": "the source says 17.4", "title": lit["title"]},
            {"id": "gone-1", "digest": "fedcba9876543210", "status": "unsure",
             "note": "which table?", "title": "A sentence since removed"},
            {"id": "claim-1", "digest": items.items[1]["digest"], "status": "maybe"},
        ],
    })  # fmt: skip
    brought = import_answers(tmp_path, answers, items)
    assert brought.recorded == ()
    assert [c for c, _ in brought.stale] == [lit["title"]]
    assert brought.unknown == ("A sentence since removed",)
    assert [c for c, _ in brought.refused] == ["Arrests reflect enforcement"]
    written = {d.id: d for d in read_decisions(tmp_path)}
    assert set(written) == {"lit-1", "gone-1"}
    assert written["lit-1"].digest == "0123456789abcdef"
    assert written["lit-1"].note == "the source says 17.4"
    assert written["gone-1"].note == "which table?"
    standing = status(tmp_path, items)
    assert standing.outstanding == len(items.outstanding)
    assert [d.id for d in standing.stale] == ["lit-1"]
    assert [d.id for d in standing.orphaned] == ["gone-1"]
    assert standing.wrong == () and standing.counting == ()


def test_an_old_answer_imported_late_does_not_take_the_place_of_a_current_one(
    tmp_path: Path,
) -> None:
    """Recording stale answers made it possible: an earlier round's file imported after this
    round's would otherwise have put every item it named back in the queue."""
    path = write_items(tmp_path)
    items = load_items(tmp_path, path)
    current = answers_for(items, by="A Person", statuses={"lit-1": "ok"})
    import_answers(tmp_path, _send(tmp_path, "now.json", current), items)
    old = answers_for(items, by="A Person", statuses={"lit-1": "wrong"}, bundle="b0")
    old["answers"][0]["digest"] = "0123456789abcdef"
    old["answers"][0]["note"] = "an earlier version"
    import_answers(tmp_path, _send(tmp_path, "then.json", old), items)
    standing = status(tmp_path, items)
    assert standing.answered == {"lit-1": {"A Person"}} and standing.stale == ()
    # Round 1 of #455: counting for nothing, the flag and its note are still said.
    assert [(d.status, d.note) for d in standing.earlier] == [("wrong", "an earlier version")]


def test_a_file_from_no_registered_page_is_recorded_as_claimed(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Decision 4 (a): a `/1` file, or one from a page built on another clone, is recorded, and
    said to be the file's word. A name `authors.yaml` has is recorded as the author's name; one
    it has not is recorded as given, and marked."""
    from manuscript_guard.cli import _checking_items, load_project, main

    items = _checking_items(load_project(project)[0], None)
    first = items.items[0]
    files = []
    for name, by in [("ada.json", "Example"), ("cy.json", "Cy Stranger")]:
        files.append(str(_send(project, name, {
            "schema": "manuscript-guard/checking-answers/1", "by": by, "bundle": "elsewhere",
            "answers": [{"id": first["id"], "digest": first["digest"], "status": "ok"}],
        })))  # fmt: skip
    capsys.readouterr()
    assert main(["checker", "import", str(project), "--answers", *files]) == 0
    said = capsys.readouterr().out
    assert "ada.json: 1 decision(s) recorded for Ada Example (claimed:" in said, said
    assert "cy.json: 1 decision(s) recorded for Cy Stranger (claimed:" in said, said
    assert "not an author in authors.yaml" in said.splitlines()[1]
    assert main(["checker", "status", str(project)]) == 0
    said = capsys.readouterr().out
    assert "  Ada Example: 1 ok (1 claimed, from no page in checks/bundles.csv)" in said, said
    assert ("  Cy Stranger: 1 ok (1 claimed, from no page in checks/bundles.csv; not an "
            "author in authors.yaml)") in said, said


def test_a_page_for_someone_not_an_author_is_built_and_says_so(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from manuscript_guard.cli import main

    assert main(["checker", "build", str(project), "--for", "Dee Colleague", "--to", "Me"]) == 0
    assert "Dee Colleague is not an author in authors.yaml" in capsys.readouterr().out
    page = _page(project / "checks" / "check-dee-colleague.html")
    assert page["person"] == {"name": "Dee Colleague", "orcid": ""} and page["to"] == "Me"
    assert main(["checker", "build", str(project)]) == 2
    assert "--all" in capsys.readouterr().err


# ---------------------------------------------------------------- round 1 of #455


def _authors(project: Path, people: list[dict]) -> None:
    """authors.yaml with these authors in place of the example's two."""
    import yaml

    path = project / "authors.yaml"
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    template = document["authors"][-1]
    document["authors"] = [
        {**{k: v for k, v in template.items() if k != "orcid"}, "corresponding": False,
         **person} for person in people
    ]  # fmt: skip
    document["authors"][0]["corresponding"] = True
    document.pop("roles", None)
    path.write_text(yaml.safe_dump(document, allow_unicode=True), encoding="utf-8")


def test_two_authors_who_share_a_full_name_are_refused_and_the_others_are_not(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Round 2 of #455: both were recorded as "Wei Zhang", so one's "wrong" was replaced by the
    other's "ok"; a key made of the ORCID iD moves when authors.yaml does. So checker refuses
    them, and only them."""
    from manuscript_guard.cli import _checking_items, load_project, main

    _authors(project, [
        {"given": "Ada", "family": "Example"},
        {"given": "Wei", "family": "Zhang", "orcid": "0000-0002-1825-0097"},
        {"given": "wei", "family": "zhang", "orcid": "0000-0001-5109-3700"},
    ])  # fmt: skip
    capsys.readouterr()
    assert main(["checker", "build", str(project), "--all"]) == 0
    said = capsys.readouterr().out
    assert "left out: two authors are named Wei Zhang; checker cannot keep their answers " \
        "apart" in said, said
    assert [p.name for p in (project / "checks").glob("check-*.html")] == [
        "check-ada-example.html"]
    assert main(["checker", "build", str(project), "--for", "Wei Zhang"]) == 2
    assert "two authors are named Wei Zhang" in capsys.readouterr().err
    assert main(["checker", "build", str(project), "--for", "0000-0001-5109-3700"]) == 2
    assert main(["checker", "build", str(project), "--for", "A Colleague"]) == 0
    page = _page(project / "checks" / "check-a-colleague.html")
    assert page["by"] == page["person"]["name"] == "A Colleague"

    items = _checking_items(load_project(project)[0], None)
    one = {"id": items.items[0]["id"], "digest": items.items[0]["digest"], "status": "ok"}
    for by, orcid in (("Wei Zhang", ""), ("Somebody", "0000-0002-1825-0097")):
        answers = _send(project, "wz.json", {
            "schema": "manuscript-guard/checking-answers/2", "by": by, "orcid": orcid,
            "answers": [one]})  # fmt: skip
        capsys.readouterr()
        assert main(["checker", "import", str(project), "--answers", str(answers)]) == 2
        assert "two authors are named Wei Zhang" in capsys.readouterr().err
    assert _rows(project) == []

    # Every author a namesake: --all has nobody to build for, and says why.
    _authors(project, [{"given": "Wei", "family": "Zhang", "email": "w1@invalid.example"},
                       {"given": "Wei", "family": "Zhang", "email": "w2@invalid.example"}])
    capsys.readouterr()
    assert main(["checker", "build", str(project), "--all"]) == 2
    assert "two authors are named Wei Zhang" in capsys.readouterr().err


def test_two_authors_given_one_orcid_are_refused_by_name_of_the_id(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Two authors with one iD raised a ValueError from inside the lookup."""
    from manuscript_guard.cli import main

    _authors(project, [{"given": "Ada", "family": "Example", "orcid": "0000-0002-1825-0097"},
                       {"given": "Bea", "family": "Sample", "orcid": "0000-0002-1825-0097"}])
    for argv in (["--all"], ["--for", "Ada Example"]):
        capsys.readouterr()
        assert main(["checker", "build", str(project), *argv]) == 2
        assert "gives the ORCID iD 0000-0002-1825-0097 to two authors" in capsys.readouterr().err
    answers = _send(project, "a.json", {
        "schema": "manuscript-guard/checking-answers/1", "by": "Ada Example", "answers": []})
    assert main(["checker", "import", str(project), "--answers", str(answers)]) == 2
    assert "to two authors" in capsys.readouterr().err


def test_a_page_s_file_name_is_the_same_in_every_run_and_never_another_person_s(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Round 2 of #455: numbered by order, "Jose Garcia" built alone took the file "José
    García" had been given in the run before, and replaced José's page with his own."""
    from manuscript_guard.cli import main

    _authors(project, [{"given": "José", "family": "García"}])
    assert main(["checker", "build", str(project), "--all"]) == 0
    plain = project / "checks" / "check-jose-garcia.html"
    assert _page(plain)["by"] == "José García"
    assert main(["checker", "build", str(project), "--for", "Jose Garcia"]) == 0
    assert _page(plain)["by"] == "José García"
    _authors(project, [{"given": "José", "family": "García"},
                       {"given": "Jose", "family": "Garcia"}])  # fmt: skip
    for _run in range(2):
        assert main(["checker", "build", str(project), "--all"]) == 0
        built = {p.name: _page(p)["by"] for p in (project / "checks").glob("check-*.html")}
        assert sorted(built.values()) == ["Jose Garcia", "José García", "José García"]
        assert built["check-jose-garcia.html"] == "José García"
        assert len(built) == 3
    # A file the register gives to someone else is not replaced.
    capsys.readouterr()
    assert main(["checker", "build", str(project), "--for", "Jose Garcia",
                 "-o", str(plain)]) == 2  # fmt: skip
    assert "is the page built for José García" in capsys.readouterr().err
    assert _page(plain)["by"] == "José García"


def test_a_page_that_cannot_be_written_leaves_nothing_behind(
    project: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A write that failed half way left its `.part` beside the pages."""
    from manuscript_guard.cli import main

    stale = project / "checks" / "check-ada-example.html.part"
    stale.parent.mkdir(parents=True, exist_ok=True)
    stale.write_text("from a run that failed", encoding="utf-8")
    real = Path.write_bytes

    def full(self: Path, data: bytes) -> int:
        if self.name.endswith(".part"):
            real(self, data[:10])
            raise OSError("no space left on the device")
        return real(self, data)

    monkeypatch.setattr(Path, "write_bytes", full)
    assert main(["checker", "build", str(project), "--for", "Ada Example"]) == 2
    assert "could not be written" in capsys.readouterr().err
    assert list((project / "checks").glob("check-*")) == []
    monkeypatch.setattr(Path, "write_bytes", real)
    stale.write_text("from a run that failed", encoding="utf-8")
    assert main(["checker", "build", str(project), "--for", "Ada Example"]) == 0
    assert [p.name for p in (project / "checks").glob("check-*")] == ["check-ada-example.html"]


def test_an_author_named_with_another_orcid_is_refused_or_kept_apart(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An iD no author has was passed over, and the file resolved by its name alone: Ada's
    decisions, from a file giving another person's iD. And a name typed with a combining accent
    was not the author's."""
    from manuscript_guard.cli import _checking_items, load_project, main

    items = _checking_items(load_project(project)[0], None)
    one = {"id": items.items[0]["id"], "digest": items.items[0]["digest"], "status": "ok"}
    other = _send(project, "other.json", {
        "schema": "manuscript-guard/checking-answers/2", "by": "Ada Example",
        "orcid": "0000-0003-1415-9269", "answers": [one]})  # fmt: skip
    capsys.readouterr()
    assert main(["checker", "import", str(project), "--answers", str(other)]) == 0
    said = capsys.readouterr().out
    assert "for Ada Example <0000-0003-1415-9269> (claimed:" in said, said
    assert "ORCID differs from authors.yaml" in said
    assert main(["checker", "status", str(project)]) == 0
    assert "Ada Example <0000-0003-1415-9269>: 1 ok (1 claimed" in capsys.readouterr().out

    # From a registered page, built before authors.yaml gave Ada another iD: refused.
    assert main(["checker", "build", str(project), "--for", "Ada Example"]) == 0
    ada = _page(project / "checks" / "check-ada-example.html")
    path = project / "authors.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace(
        "0000-0002-1825-0097", "0000-0003-1415-9269"), encoding="utf-8")  # fmt: skip
    rows = len(_rows(project))
    registered = _send(project, "ada.json", _saved(ada, {one["id"]: "ok"}))
    capsys.readouterr()
    assert main(["checker", "import", str(project), "--answers", str(registered)]) == 2
    refused = capsys.readouterr().err
    assert "does not give that name that iD now" in refused and "rebuild the page" in refused
    assert len(_rows(project)) == rows

    decomposed = "Jose" + chr(0x301) + " Garci" + chr(0x301) + "a"
    _authors(project, [{"given": "José", "family": "García"}])
    accented = _send(project, "jg.json", {
        "schema": "manuscript-guard/checking-answers/1", "by": decomposed, "answers": [one]})
    capsys.readouterr()
    assert main(["checker", "import", str(project), "--answers", str(accented)]) == 0
    said = capsys.readouterr().out
    assert "recorded for José García (claimed:" in said and "not an author" not in said, said


def test_a_file_of_the_wrong_shape_is_refused_before_anything_is_written(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """`"answers": 5` raised a TypeError in the middle of an import, after the files before it
    had been written."""
    from manuscript_guard.cli import _checking_items, load_project, main

    items = _checking_items(load_project(project)[0], None)
    one = {"id": items.items[0]["id"], "digest": items.items[0]["digest"], "status": "ok"}
    good = _send(project, "good.json", {
        "schema": "manuscript-guard/checking-answers/1", "by": "Ada Example", "answers": [one]})
    for broken in ({"answers": 5}, {"answers": [5]}, {"answers": [{**one, "status": 1}]},
                   {"answers": [{**one, "note": ["x"]}]}, {"answers": [{**one, "id": ""}]},
                   {"answers": [{**one, "digest": 7}]}, {"by": ["Ada"]}):  # fmt: skip
        bad = _send(project, "bad.json", {
            "schema": "manuscript-guard/checking-answers/1", "by": "Blaise Sample",
            "answers": [one], **broken})  # fmt: skip
        capsys.readouterr()
        assert main(["checker", "import", str(project), "--answers", str(good), str(bad)]) == 2
        assert "bad.json" in capsys.readouterr().err, broken
        assert _rows(project) == [], broken


def test_a_file_imported_again_after_a_later_one_changes_nothing(tmp_path: Path) -> None:
    """A, then B, then A again: A's old answer was the latest once more."""
    items = load_items(tmp_path, write_items(tmp_path))
    a = answers_for(items, by="A Person", statuses={"lit-1": "ok"})
    b = answers_for(items, by="A Person", statuses={"lit-1": "wrong"})
    b["answers"][0]["at"] = "2026-10-09T09:00:00"
    b["answers"][0]["note"] = "it says 17.4"
    for document in (a, b, a):
        import_answers(tmp_path, _send(tmp_path, "x.json", document), items)
    assert [d.status for d in status(tmp_path, items).wrong] == ["wrong"]
    assert len(_rows(tmp_path)) == 2
    # Changing one's mind back is an answer given at another time, and it is recorded.
    again = answers_for(items, by="A Person", statuses={"lit-1": "ok"})
    again["answers"][0]["at"] = "2026-10-10T09:00:00"
    import_answers(tmp_path, _send(tmp_path, "x.json", again), items)
    assert status(tmp_path, items).wrong == ()


def test_a_bare_answer_imported_again_after_a_later_one_is_the_latest_once_more(
    tmp_path: Path,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A re-import is skipped by its answer, not by its
    file"): an answer with no `at` of its own is held to the person's latest decision only.
    Imported, superseded, and imported again, it is written a second time and counts once more;
    a stamped answer imported again after a later one is passed over."""
    items = load_items(tmp_path, write_items(tmp_path))
    bare = answers_for(items, by="A Person", statuses={"lit-1": "ok"})
    del bare["answers"][0]["at"]
    later = answers_for(items, by="A Person", statuses={"lit-1": "wrong"})
    later["answers"][0]["at"] = "2026-10-09T09:00:00"
    later["answers"][0]["note"] = "it says 17.4"
    brought = [import_answers(tmp_path, _send(tmp_path, "x.json", document), items)
               for document in (bare, bare, later, bare)]  # fmt: skip
    assert [one.skipped for one in brought] == [0, 1, 0, 0]
    assert len(_rows(tmp_path)) == 3
    assert status(tmp_path, items).by_person["A Person"] == {"ok": 1}
    # The stamped one, imported again after the bare one: passed over.
    assert import_answers(tmp_path, _send(tmp_path, "x.json", later), items).skipped == 1
    assert len(_rows(tmp_path)) == 3
    assert status(tmp_path, items).by_person["A Person"] == {"ok": 1}


def test_a_rebuilt_page_brings_back_answers_already_recorded_and_adds_nothing(
    tmp_path: Path,
) -> None:
    """The browser keeps the answers given on the last page, and the rebuilt page exports them
    under its own identifier."""
    items = load_items(tmp_path, write_items(tmp_path))
    answers = answers_for(items, by="A Person", statuses={"lit-1": "ok", "claim-1": "wrong"})
    import_answers(tmp_path, _send(tmp_path, "x.json", answers), items)
    answers["bundle"] = "rebuilt"
    brought = import_answers(tmp_path, _send(tmp_path, "x.json", answers), items)
    assert brought.skipped == 2 and len(_rows(tmp_path)) == 2


def test_a_register_that_cannot_be_written_leaves_no_page(
    project: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from manuscript_guard.checking import register
    from manuscript_guard.cli import main

    def refuse(*_args, **_kwargs) -> None:
        raise PermissionError("checks/bundles.csv is open in another program")

    monkeypatch.setattr(register, "append_row", refuse)
    capsys.readouterr()
    assert main(["checker", "build", str(project), "--all"]) == 2
    assert "could not be written" in capsys.readouterr().err
    assert list((project / "checks").glob("check-*")) == []


def test_a_page_rebuilt_for_one_person_keeps_their_storage_and_no_one_elses(
    project: Path,
) -> None:
    from manuscript_guard.cli import main

    pages = []
    for name in ("Ada Example", "Ada Example", "Blaise Sample"):
        assert main(["checker", "build", str(project), "--for", name]) == 0
        pages.append(_page(project / "checks" / f"check-{name.lower().replace(' ', '-')}.html"))
    assert pages[0]["storage"] == pages[1]["storage"] != pages[2]["storage"]
    assert pages[0]["bundle"] != pages[1]["bundle"]


def test_a_page_rebuilt_after_an_item_changed_keeps_unsent_answers_under_another_key(
    tmp_path: Path,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A file rebuilt after the items changed loses a
    co-author's unsent progress"): the browser keeps answers under the page's `storage`, a
    digest of the items' digests and the person's name. A rebuild with nothing changed keeps
    it, though the page's identifier changes; a rebuild after one item changed does not."""
    from manuscript_guard.checking.bundle import TEMPLATE

    path = write_items(tmp_path)

    def built(name: str) -> dict:
        out, _ = build_bundle(load_items(tmp_path, path), person="A Person", title="A paper",
                              out=tmp_path / name)  # fmt: skip
        return _page(out)

    first, again = built("first.html"), built("again.html")
    assert first["storage"] == again["storage"] and first["bundle"] != again["bundle"]
    document = json.loads(path.read_text(encoding="utf-8"))
    document["items"][1]["sentences"][0]["text"] = "Arrests mainly reflect enforcement, it seems."
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    assert built("changed.html")["storage"] != first["storage"]
    page = TEMPLATE.read_text(encoding="utf-8")
    assert 'const KEY = "mg-checks-" + (BUNDLE.storage || BUNDLE.bundle);' in page
    assert "localStorage.getItem(KEY)" in page and "localStorage.setItem(KEY," in page


def test_status_marks_each_claimed_decision_and_tells_a_namesake_from_a_stranger(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A family name two authors share was reported "not an author in authors.yaml"."""
    from manuscript_guard.cli import _checking_items, load_project, main

    items = _checking_items(load_project(project)[0], None)
    one = {"id": items.items[0]["id"], "digest": items.items[0]["digest"], "status": "wrong",
           "note": "no"}  # fmt: skip
    claimed = _send(project, "c.json", {
        "schema": "manuscript-guard/checking-answers/1", "by": "Ada Example", "answers": [one]})
    assert main(["checker", "import", str(project), "--answers", str(claimed)]) == 0
    capsys.readouterr()
    assert main(["checker", "status", str(project)]) == 0
    said = capsys.readouterr().out
    assert f"[wrong] Ada Example (claimed) on {items.items[0]['title']}: no" in said, said
    _authors(project, [{"given": "Ada", "family": "Example", "orcid": "0000-0002-1825-0097"},
                       {"given": "Bea", "family": "Example"}])  # fmt: skip
    assert main(["checker", "status", str(project)]) == 0
    assert "not an author" not in capsys.readouterr().out


# ---------------------------------------------------------------- round 3 of #455


def test_a_namesake_reached_by_e_mail_or_family_name_is_refused(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """One namesake's e-mail address resolved to the shared name, and merged their decisions."""
    from manuscript_guard.cli import _checking_items, load_project, main

    _authors(project, [
        {"given": "Ada", "family": "Example"},
        {"given": "Wei", "family": "Zhang", "email": "w1@invalid.example"},
        {"given": "Wei", "family": "Zhang", "email": "w2@invalid.example"},
    ])  # fmt: skip
    for said in ("w1@invalid.example", "Zhang"):
        capsys.readouterr()
        assert main(["checker", "build", str(project), "--for", said]) == 2, said
        assert "Wei Zhang" in capsys.readouterr().err
    items = _checking_items(load_project(project)[0], None)
    one = {"id": items.items[0]["id"], "digest": items.items[0]["digest"], "status": "ok"}
    for said in ("w1@invalid.example", "Zhang"):
        answers = _send(project, "w.json", {
            "schema": "manuscript-guard/checking-answers/1", "by": said, "answers": [one]})
        capsys.readouterr()
        assert main(["checker", "import", str(project), "--answers", str(answers)]) == 2, said
        assert "Wei Zhang" in capsys.readouterr().err
    assert _rows(project) == []


def test_decisions_under_a_name_that_became_shared_are_marked(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from manuscript_guard.cli import _checking_items, load_project, main

    items = _checking_items(load_project(project)[0], None)
    one = {"id": items.items[0]["id"], "digest": items.items[0]["digest"], "status": "ok"}
    answers = _send(project, "a.json", {
        "schema": "manuscript-guard/checking-answers/1", "by": "Ada Example", "answers": [one]})
    assert main(["checker", "import", str(project), "--answers", str(answers)]) == 0
    _authors(project, [{"given": "Ada", "family": "Example", "email": "a1@invalid.example"},
                       {"given": "Ada", "family": "Example", "email": "a2@invalid.example"}])
    capsys.readouterr()
    assert main(["checker", "status", str(project)]) == 0
    assert "recorded before this name became shared" in capsys.readouterr().out


def test_two_authors_of_one_name_each_get_a_recap_row_counting_both(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A known gap (DESIGN.md, Known gaps, "Two authors of one name share their row's
    counts"): decisions recorded under a name before a second author of that name was added
    are counted in the row of each author `authors.yaml` gives under it."""
    from manuscript_guard.cli import _checking_items, load_project, main

    items = _checking_items(load_project(project)[0], None)
    first, second = items.items[0], items.items[1]
    for name, item in (("a.json", first), ("b.json", second)):
        answers = _send(project, name, {
            "schema": "manuscript-guard/checking-answers/1", "by": "Ada Example",
            "answers": [{"id": item["id"], "digest": item["digest"], "status": "ok"}]})
        assert main(["checker", "import", str(project), "--answers", str(answers)]) == 0
    _authors(project, [{"given": "Ada", "family": "Example", "email": "a1@invalid.example"},
                       {"given": "Ada", "family": "Example", "email": "a2@invalid.example"},
                       {"given": "Blaise", "family": "Sample"}])  # fmt: skip
    capsys.readouterr()
    assert main(["checker", "recap", str(project)]) == 0
    rows = [line for line in _recap(project).splitlines()
            if line.startswith(("| Ada Example", "| Blaise Sample"))]  # fmt: skip
    assert len(rows) == 3, rows
    assert [row.split(" | ")[1:] for row in rows] == [
        ["2", "0", "0", "0", "0", "2 |"], ["2", "0", "0", "0", "0", "2 |"],
        ["0", "0", "0", "0", "0", "0 |"]], rows  # fmt: skip


def test_all_refuses_before_writing_anything_where_one_file_is_another_person_s(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A `--for` page for someone else, at the file `--all` gives an author, stopped `--all`
    half way, with some pages written and others not."""
    from manuscript_guard.cli import main

    taken = project / "checks" / "check-blaise-sample.html"
    assert main(["checker", "build", str(project), "--for", "A Colleague",
                 "-o", str(taken)]) == 0  # fmt: skip
    stale = project / "checks" / "check-ada-example.html.part"
    stale.write_text("from a run that failed", encoding="utf-8")
    capsys.readouterr()
    assert main(["checker", "build", str(project), "--all"]) == 2
    said = capsys.readouterr().err
    assert "checks/check-blaise-sample.html is the page built for A Colleague" in said, said
    assert [p.name for p in (project / "checks").glob("check-*")] == ["check-blaise-sample.html"]
    assert len(_register(project)) == 1


@pytest.mark.skipif(__import__("os").name != "nt", reason="names differ by case only on Windows")
def test_a_file_named_in_other_capitals_is_the_same_file(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from manuscript_guard.cli import main

    assert main(["checker", "build", str(project), "--for", "Ada Example"]) == 0
    other = project / "checks" / "CHECK-ADA-EXAMPLE.html"
    capsys.readouterr()
    assert main(["checker", "build", str(project), "--for", "Blaise Sample",
                 "-o", str(other)]) == 2  # fmt: skip
    assert "is the page built for Ada Example" in capsys.readouterr().err


def test_a_page_outside_the_project_is_registered_by_its_whole_path(
    project: Path, tmp_path: Path
) -> None:
    from manuscript_guard.cli import main

    out = tmp_path / "elsewhere" / "for-ada.html"
    assert main(["checker", "build", str(project), "--for", "Ada Example", "-o", str(out)]) == 0
    (row,) = _register(project)
    assert Path(row["file"]) == out.resolve() and Path(row["file"]).is_absolute()
    assert main(["checker", "build", str(project), "--for", "Blaise Sample",
                 "-o", str(out)]) == 2  # fmt: skip


# ---------------------------------------------------------------- the Methods against the code
#
# Task 1, PR 2 (2026-10-28). Each claim G9 reads is an item beside the code of the steps it
# points at, and each Methods paragraph that points at no step is one saying no code is linked
# to it. The id is the file, the steps and the claim's place, so an edited text stales its item
# rather than orphaning it; the digest holds the code through G9's digest of it read as code.


def _methods(document: dict) -> list[dict]:
    return [item for item in document["items"] if item["group"] == "methods"]


def _rerun(root: Path) -> None:
    """What running the analysis again records of its steps and its script, without the
    minute the run takes: each step's lines and digest, as the emitter takes them, and the
    script's digest."""
    from manuscript_guard.digests import source_digest
    from manuscript_guard.emit_code import step_code

    for path in (root / "results").glob("*.json"):
        document = json.loads(path.read_text(encoding="utf-8"))
        if not document.get("steps"):
            continue
        script = root / document["provenance"]["generated_by"]
        for name, spec in document["steps"].items():
            found = step_code(script, spec["lines"][0] - 1, name)
            assert found is not None, name
            document["steps"][name] = found
        document["provenance"]["generated_by_sha256"] = source_digest(script)
        path.write_text(json.dumps(document, indent=1), encoding="utf-8")


def _edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, old
    path.write_text(text.replace(old, new), encoding="utf-8")


def test_each_g9_claim_is_one_methods_item_with_its_text(project: Path) -> None:
    """One item per claim G9 reads, the anchors side by side giving one item with both steps,
    the claim's text with its values filled in and marked; and each open Methods paragraph."""
    from manuscript_guard.checking.methods import NO_CODE
    from manuscript_guard.cli import load_project
    from manuscript_guard.gates.methods import anchored

    claims, open_ = anchored(load_project(project)[0])
    items = _methods(produced(project))
    stepped = [item for item in items if item["facts"][0][1] != f"none: {NO_CODE}"]
    assert [item["facts"][0][1] for item in stepped] == [", ".join(c.steps) for c in claims]
    assert [item["facts"][0][1] for item in stepped] == [
        "ror, ci", "signal", "adjusted", "controls"]  # fmt: skip
    ror = stepped[0]
    assert ror["sentences"][0]["text"].endswith("for comparison with signal-detection practice.")
    assert "alpha of 0.05;" in ror["sentences"][0]["text"]
    assert ror["sentences"][0]["mark"] == ["0.05"]
    assert ["results.param.alpha", "0.05"] in ror["facts"]
    # The table and the interval are functions the steps call, which the controls share (PR 3
    # of wave 3), and each is shown beside the step that calls it.
    assert [e["caption"] for e in ror["evidence"]] == [
        "step ror, in analysis/01_disproportionality.py",
        "function two_by_two, which step ror calls, in analysis/01_disproportionality.py",
        "step ci, in analysis/01_disproportionality.py",
        "function wald, which step ci calls, in analysis/01_disproportionality.py",
    ]
    assert ror["evidence"][0]["lines"][0][1].strip().startswith("a, b, c, d = two_by_two(")
    assert len(items) - len(stepped) == len(open_) > 0
    # How the pair stands in methods.lock is not shown: it would give the answer away.
    shown = json.dumps(items)
    assert "read_on" not in shown and "never read" not in shown and "methods.lock" not in shown


def test_editing_one_methods_claim_stales_only_its_item(project: Path) -> None:
    before = {item["id"]: item for item in _methods(produced(project))}
    _edit(project / "manuscript" / "main.md", "No p-value threshold was used",
          "No P value threshold was used")  # fmt: skip
    after = {item["id"]: item for item in _methods(produced(project))}
    assert set(after) == set(before)
    changed = [key for key in after if digest_of(after[key]) != digest_of(before[key])]
    assert [after[key]["facts"][0][1] for key in changed] == ["signal"]


def test_a_comment_edit_in_a_step_keeps_the_digest_and_a_code_edit_changes_it(
    project: Path,
) -> None:
    """Decision 1 (a): the code is in the digest as G9's digest of it read as code. A comment
    edited, or lines added above the step, and the run made again, keeps every answer; a
    change to what the code does stales the items of that step only."""
    script = project / "analysis" / "01_disproportionality.py"

    def digests() -> dict[str, str]:
        return {item["facts"][0][1]: digest_of(item) for item in _methods(produced(project))}

    first = digests()
    _edit(script, "# The normal quantile for that alpha", "# The quantile of the normal for alpha")
    _edit(script, '    with em.step("ror"):', '    # Counted once.\n\n    with em.step("ror"):')
    _rerun(project)
    assert digests() == first
    _edit(script, "high90 = math.exp(math.log(ror) + 1.645 * se)",
          "high90 = math.exp(math.log(ror) + 1.64 * se)")  # fmt: skip
    _rerun(project)
    now = digests()
    assert [steps for steps in first if now[steps] != first[steps]] == ["ror, ci"]


def test_code_changed_since_its_run_is_said_on_the_page_and_by_build(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from manuscript_guard.checking.methods import CHANGED
    from manuscript_guard.cli import main

    _edit(project / "analysis" / "01_disproportionality.py", "+ 1.645 * se)", "+ 1.64 * se)")
    ci = next(item for item in _methods(produced(project)) if "ci" in item["facts"][0][1])
    assert {block.get("note") for block in ci["evidence"]} == {CHANGED}
    assert main(["checker", "build", str(project), "--for", "Ada Example"]) == 0
    said = capsys.readouterr().out
    assert ("methods: analysis/01_disproportionality.py has changed since the run that recorded "
            "step(s) ror, ci, signal, adjusted, controls, so the code a co-author is shown may "
            "not be what ran") in said, said


def test_an_ok_on_code_edited_and_not_run_again_stands_until_the_run(project: Path) -> None:
    """A known gap (DESIGN.md, Known gaps, "An "ok" given on code edited and not yet run again
    is about the old code"): built after the script was edited and before the run, the page
    shows the edited lines with the warning, while the item's digest is the old run's. An ok
    given on it counts until the run is made, and then goes stale, since the code changed."""
    from manuscript_guard.checking.methods import CHANGED
    from manuscript_guard.cli import _checking_items, load_project

    def ci():
        items = _checking_items(load_project(project)[0], None)
        return items, next(item for item in items.items
                           if item["group"] == "methods" and item["facts"][0][1] == "ror, ci")

    _, before = ci()
    _edit(project / "analysis" / "01_disproportionality.py", "+ 1.645 * se)", "+ 1.64 * se)")
    items, edited = ci()
    assert edited["id"] == before["id"] and edited["digest"] == before["digest"]
    assert {block.get("note") for block in edited["evidence"]} == {CHANGED}
    shown = [text for block in edited["evidence"] for _n, text in block.get("lines") or ()]
    assert any("+ 1.64 * se)" in text for text in shown), shown
    sent = {"schema": "manuscript-guard/checking-answers/1", "by": "Ada Example", "bundle": "x",
            "answers": [{"id": edited["id"], "digest": edited["digest"], "status": "ok",
                         "at": "2026-10-28T09:00:00+09:00"}]}  # fmt: skip
    assert [d.id for d in import_answers(project, _send(project, "ok.json", sent), items)
            .recorded] == [edited["id"]]  # fmt: skip
    assert status(project, items).answered.get(edited["id"]) == {"Ada Example"}
    _rerun(project)
    items, ran = ci()
    assert ran["id"] == edited["id"] and ran["digest"] != edited["digest"]
    standing = status(project, items)
    assert edited["id"] not in standing.answered
    assert [(d.id, d.status) for d in standing.stale] == [(edited["id"], "ok")]


def test_an_unanchored_methods_paragraph_is_an_item_and_one_elsewhere_is_not(
    project: Path,
) -> None:
    """Decision 2 (a). A paragraph G9 reads as the Methods' and holding no anchor is asked with
    "no code is linked to this text"; a paragraph outside the Methods holding none is not."""
    from manuscript_guard.checking.methods import NO_CODE

    main_md = project / "manuscript" / "main.md"
    _edit(main_md, "Reporting follows the checklist declared in `paper.yaml`.",
          "Reporting follows the checklist declared in `paper.yaml`.\n\n"
          "Ethics approval was not needed for synthetic data.")  # fmt: skip
    text = main_md.read_text(encoding="utf-8")
    main_md.write_text(text + "\n\n# Afterword\n\nNobody wrote code for this sentence.\n",
                       encoding="utf-8")  # fmt: skip
    items = _methods(produced(project))
    said = {item["sentences"][0]["text"]: item for item in items}
    ethics = said["Ethics approval was not needed for synthetic data."]
    assert ethics["facts"][0] == ["Steps", f"none: {NO_CODE}"]
    assert ethics["evidence"][0]["kind"] == "none"
    assert ethics["evidence"][0]["caption"] == NO_CODE
    assert "Nobody wrote code for this sentence." not in said


def test_an_open_methods_paragraph_added_above_others_moves_their_ids_and_stales_answers(
    project: Path,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "An open Methods paragraph is known by its place"):
    one added above the last open paragraph of a file takes its identifier, so the answer
    given on it goes stale and does not move onto the new text; the open paragraphs above
    keep their identifiers and their answers."""
    from manuscript_guard.checking.methods import NO_CODE
    from manuscript_guard.cli import _checking_items, load_project

    def opened():
        items = _checking_items(load_project(project)[0], None)
        return items, [item for item in items.items if item["group"] == "methods"
                       and item["facts"][0][1] == f"none: {NO_CODE}"]  # fmt: skip

    items, before = opened()
    last = "Reporting follows the checklist declared in `paper.yaml`."
    assert before[-1]["sentences"][0]["text"] == last and len(before) == 4
    sent = {"schema": "manuscript-guard/checking-answers/1", "by": "Ada Example", "bundle": "x",
            "answers": [{"id": item["id"], "digest": item["digest"], "status": "ok",
                         "at": "2026-10-28T09:00:00+09:00"} for item in before]}  # fmt: skip
    import_answers(project, _send(project, "ok.json", sent), items)
    _edit(project / "manuscript" / "main.md", last,
          f"Ethics approval was not needed for synthetic data.\n\n{last}")  # fmt: skip
    items, after = opened()
    assert [item["id"] for item in after[:4]] == [item["id"] for item in before]
    assert after[3]["sentences"][0]["text"] == "Ethics approval was not needed for synthetic data."
    assert after[4]["sentences"][0]["text"] == last and after[4]["id"] not in {
        item["id"] for item in before}  # fmt: skip
    standing = status(project, items)
    assert [d.id for d in standing.stale] == [before[3]["id"]]
    assert {d.id for d in standing.counting} == {item["id"] for item in before[:3]}


def test_a_claim_naming_a_step_that_never_ran_is_not_sent_and_build_says_so(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from manuscript_guard.cli import main

    _edit(project / "manuscript" / "main.md", "S2 describes the model as it was fitted.",
          "S2 describes the model as it was fitted. A sensitivity analysis left out "
          "spontaneous reports from 2015. {{method.sensitivity}}")  # fmt: skip
    items = _methods(produced(project))
    assert not any("sensitivity analysis" in item["sentences"][0]["text"] for item in items)
    assert main(["checker", "build", str(project), "--for", "Ada Example"]) == 0
    said = capsys.readouterr().out
    assert "{{method.sensitivity}} names no step the analysis ran, so its text is not sent" in (
        said), said


def test_a_supplements_methods_item_shows_its_path(project: Path) -> None:
    (project / "manuscript" / "supplementary" / "S3_methods.md").write_text(
        "# Supplementary methods\n\n"
        "The counts of the two by two table were taken once over every report. {{method.ror}}\n"
        "\n"
        "The data were held on one machine.\n",
        encoding="utf-8",
    )
    items = _methods(produced(project))
    shown = {item["sentences"][0]["text"]: item["sentences"][0]["section"] for item in items}
    counted = "The counts of the two by two table were taken once over every report."
    assert shown[counted] == "supplementary/S3_methods.md"
    assert shown["The data were held on one machine."] == "supplementary/S3_methods.md"


def test_code_is_answered_only_in_a_group_that_asks_for_it(project: Path) -> None:
    """A "code needs changing" is an answer in the methods group, and refused in any other,
    with the reason: a cited sentence has no code to change."""
    from manuscript_guard.cli import _checking_items, load_project

    items = _checking_items(load_project(project)[0], None)
    method = next(item for item in items.items if item["group"] == "methods")
    claim = next(item for item in items.items if item["group"] == "claim")
    sent = {
        "schema": "manuscript-guard/checking-answers/1", "by": "Ada Example", "bundle": "x",
        "answers": [
            {"id": item["id"], "digest": item["digest"], "status": "code",
             "note": "the 90% interval uses 1.645 and the text says nothing of it"}
            for item in (method, claim)
        ],
    }  # fmt: skip
    brought = import_answers(project, _send(project, "code.json", sent), items)
    assert [d.id for d in brought.recorded] == [method["id"]]
    assert [called for called, _why in brought.refused] == [claim["title"]]
    assert "which its group does not ask" in brought.refused[0][1]
    assert [d.status for d in status(project, items).wrong] == ["code"]


def test_a_python_step_shows_each_function_it_calls_as_a_block(tmp_path: Path) -> None:
    from manuscript_guard.checking.methods import Ran, code_blocks
    from manuscript_guard.contracts.results import Step

    (tmp_path / "a.py").write_text(
        "import x\n\n\n@cache\ndef helper(v):\n    return v + 1\n\n\n"
        "with em.step('s'):\n    y = helper(2)\n",
        encoding="utf-8",
    )
    step = Step("s", "a.py", "d" * 64, tmp_path / "r.json", (10, 10), ("helper", "gone"))
    blocks = code_blocks(step, Ran({"s": step}, tmp_path))
    assert [b["lines"] for b in blocks[:2]] == [
        [[10, "    y = helper(2)"]],
        [[4, "@cache"], [5, "def helper(v):"], [6, "    return v + 1"]],
    ]
    assert blocks[2]["lines"] == [] and "not defined" in blocks[2]["note"]
    r_step = Step("s", "b.R", "d" * 64, tmp_path / "r.json", (1, 1), ("helper",))
    (tmp_path / "b.R").write_text("em$step('s', { helper(2) })\n", encoding="utf-8")
    assert len(code_blocks(r_step, Ran({"s": r_step}, tmp_path))) == 1


def test_a_code_step_shows_its_function_with_the_file_and_the_commit(tmp_path: Path) -> None:
    """The study's Methods point at code its earlier runs executed: the page shows the
    function itself, found by its name in the file as it is now, with the file, the function
    and the commit named, and says when the function is no longer what the run read."""
    from manuscript_guard.checking.methods import CODE_STALE, Ran, _step_fact, code_blocks
    from manuscript_guard.contracts.results import Step
    from manuscript_guard.emit_code import definition_code

    source = ("import x\n\n\ndef helper(v):\n    return v + 1\n\n\n"
              "def fit(v):\n    return helper(v)\n")  # fmt: skip
    (tmp_path / "code").mkdir()
    (tmp_path / "code" / "fit.py").write_text("# moved down\n" + source, encoding="utf-8")
    read = definition_code(source, "fit")
    step = Step("model.fit", "code/fit.py", read["digest"], tmp_path / "r.json", (8, 9),
                ("helper",), function="fit", at="results-v1", commit="ab" * 20)  # fmt: skip
    blocks = code_blocks(step, Ran({"model.fit": step}, tmp_path))
    assert blocks[0]["caption"] == (
        "step model.fit: fit in code/fit.py, at results-v1, commit abababababab"
    )
    assert blocks[0]["lines"] == [[9, "def fit(v):"], [10, "    return helper(v)"]]
    assert blocks[1]["lines"] == [[5, "def helper(v):"], [6, "    return v + 1"]]
    assert not any("note" in block for block in blocks)
    assert _step_fact(step).startswith("fit in code/fit.py, at results-v1 (commit abababababab)")
    stale = code_blocks(step, Ran({"model.fit": step}, tmp_path, stale=frozenset({"model.fit"})))
    assert {block.get("note") for block in stale} == {CODE_STALE}
    unchecked = Step("model.fit", "code/fit.py", read["digest"], tmp_path / "r.json",
                     function="fit", at="results-v1", unchecked="no git repository")  # fmt: skip
    assert "commit not checked: no git repository" in _step_fact(unchecked)


def test_the_digest_of_code_is_its_caption_not_its_lines() -> None:
    item = {"id": "m", "group": "methods", "title": "t", "evidence": [
        {"kind": "code", "caption": "step s, in a.py", "lines": [[1, "x = 1  # one"]]}]}
    other = json.loads(json.dumps(item))
    other["evidence"][0]["lines"] = [[3, "x = 1  # the first"]]
    other["evidence"][0]["note"] = "this script has changed since the run"
    assert digest_of(item) == digest_of(other)
    other["evidence"][0]["caption"] = "step s, in b.py"
    assert digest_of(item) != digest_of(other)


def test_the_page_draws_its_answers_from_the_group_with_a_c_key() -> None:
    from manuscript_guard.checking.bundle import TEMPLATE
    from manuscript_guard.checking.produce import GROUPS

    page = TEMPLATE.read_text(encoding="utf-8")
    assert 'code: "C"' in page and "answersOf(groupOf(it.group)).some(" in page
    assert 'e.kind === "code"' in page
    methods = next(group for group in GROUPS if group["id"] == "methods")
    assert [a["status"] for a in methods["answers"]] == ["ok", "wrong", "code", "unsure"]


def test_a_projects_own_code_block_keeps_its_lines_in_the_digest() -> None:
    """Only the methods group holds its code as G9's digest among its facts; a project's own
    `code` evidence has no such digest, so an edited line stales its answers."""
    item = {"id": "own", "group": "steps", "title": "t", "evidence": [
        {"kind": "code", "caption": "the cleaning script", "lines": [[1, "x = 1"]]}]}
    other = json.loads(json.dumps(item))
    other["evidence"][0]["lines"] = [[1, "x = 2"]]
    assert digest_of(item) != digest_of(other)


def test_a_manuscript_g9_cannot_read_leaves_out_the_methods_alone(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A file in a code page is refused by G9, so its Methods are not sent and `build` names
    the file; the other groups read it with replacements, as they did, and are sent."""
    from manuscript_guard.checking.produce import produce
    from manuscript_guard.cli import load_project, main

    (project / "manuscript" / "notes.md").write_bytes(
        ("# Methods\n\nThe caf" + chr(0xE9) + " data were kept apart.\n").encode("cp1252"))
    document, unread = produce(load_project(project)[0])
    assert _methods(document) == [] and only(document, "claim")
    assert [said.split(" the Methods")[0] for said in unread] == ["methods:"], unread
    assert main(["checker", "build", str(project), "--for", "Ada Example"]) == 0
    said = capsys.readouterr().err
    assert "methods: the Methods could not be read:" in said and "notes.md" in said, said


def test_a_run_that_kept_no_digest_of_its_script_is_said_by_build(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from manuscript_guard.checking.methods import UNRECORDED
    from manuscript_guard.cli import main

    fragment = next((project / "results").glob("*.json"))
    document = json.loads(fragment.read_text(encoding="utf-8"))
    del document["provenance"]["generated_by_sha256"]
    fragment.write_text(json.dumps(document), encoding="utf-8")
    ror = _methods(produced(project))[2]
    assert {block.get("note") for block in ror["evidence"]} == {UNRECORDED}
    assert main(["checker", "build", str(project), "--for", "Ada Example"]) == 0
    said = capsys.readouterr().out
    assert ("kept no digest of analysis/01_disproportionality.py, so whether the code a "
            "co-author is shown is what ran cannot be told") in said, said


def test_a_cross_reference_in_a_methods_claim_prints_its_number(project: Path) -> None:
    _edit(project / "manuscript" / "main.md", "S2 describes the model as it was fitted.",
          "S2 describes the model as fitted, and {{ref.figure.forest}} shows it.")  # fmt: skip
    adjusted = next(item for item in _methods(produced(project))
                    if item["facts"][0][1] == "adjusted")  # fmt: skip
    assert "and Figure 1 shows it." in adjusted["sentences"][0]["text"]


def test_a_cross_reference_in_a_methods_claim_is_shown_by_name_where_the_count_is_not_exact(
    project: Path,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A cross-reference in a Methods item prints only
    where the count is exact"): with a figure sent as a file, or one placed by hand, G2's
    count of the main text's figures is not exact, and the binding is shown by its name."""
    main_md = project / "manuscript" / "main.md"
    paper = project / "paper.yaml"
    _edit(main_md, "S2 describes the model as it was fitted.",
          "S2 describes the model as fitted, and {{ref.figure.forest}} shows it.")  # fmt: skip

    def adjusted() -> str:
        return next(item for item in _methods(produced(project))
                    if item["facts"][0][1] == "adjusted")["sentences"][0]["text"]  # fmt: skip

    assert "and Figure 1 shows it." in adjusted()
    declared = paper.read_text(encoding="utf-8")
    paper.write_text(declared + "\ndisplays: {figures_as_files: 1}\n", encoding="utf-8")
    assert "and [ref.figure.forest] shows it." in adjusted()
    paper.write_text(declared, encoding="utf-8")
    main_md.write_text(main_md.read_text(encoding="utf-8") + "\n![A flow chart](flow.png)\n",
                       encoding="utf-8")  # fmt: skip
    assert "and [ref.figure.forest] shows it." in adjusted()


def test_methods_items_stand_in_the_order_the_documents_print_their_files(project: Path) -> None:
    """A file of the main text holding only an open paragraph stands before a file of the
    supplement holding a claim, as the documents print them."""
    (project / "manuscript" / "z_methods.md").write_text(
        "# Methods\n\nThe data were held on one machine.\n", encoding="utf-8")
    (project / "manuscript" / "supplementary" / "S3_methods.md").write_text(
        "# Supplementary methods\n\nThe counts were taken once. {{method.ror}}\n",
        encoding="utf-8")
    sections = list(dict.fromkeys(item["sentences"][0]["section"]
                                  for item in _methods(produced(project))))  # fmt: skip
    # The example's own supplement holds the claim of its controls (S2, PR 3 of wave 3).
    assert sections == ["main.md", "z_methods.md", "supplementary/S2_controls.md",
                        "supplementary/S3_methods.md"]  # fmt: skip


def test_an_answer_about_an_item_gone_is_not_taken_as_code(tmp_path: Path) -> None:
    path = write_items(tmp_path)
    items = load_items(tmp_path, path)
    brought = import_answers(tmp_path, _send(tmp_path, "gone.json", {
        "schema": "manuscript-guard/checking-answers/1", "by": "A Person", "bundle": "old",
        "answers": [
            {"id": "gone-1", "digest": "0123456789abcdef", "status": "code",
             "note": "the step is wrong", "title": "A Methods text since removed"},
            {"id": "gone-2", "digest": "0123456789abcdef", "status": "wrong",
             "note": "the step is wrong", "title": "Another since removed"},
        ],
    }), items)  # fmt: skip
    assert brought.unknown == ("Another since removed",)
    assert [called for called, _ in brought.refused] == ["A Methods text since removed"]
    assert "its group cannot be known" in brought.refused[0][1]


def test_an_answer_but_ok_without_a_note_is_refused_at_import(tmp_path: Path) -> None:
    """The page asks for the reason before it moves on; a file edited by hand, or written by
    something else, is held to the same."""
    path = write_items(tmp_path)
    items = load_items(tmp_path, path)
    sent = answers_for(items, by="A Person", statuses={"lit-1": "wrong", "claim-1": "ok"})
    sent["answers"][0]["note"] = "  "
    brought = import_answers(tmp_path, _send(tmp_path, "bare.json", sent), items)
    assert [d.id for d in brought.recorded] == ["claim-1"]
    why = "answered 'wrong' with no note saying why"
    assert brought.refused == ((items.items[0]["title"], why),)


def test_impact_tells_a_main_text_methods_file_from_the_supplements(project: Path) -> None:
    from manuscript_guard.checking.store import Decision, _append
    from manuscript_guard.cli import load_project
    from manuscript_guard.contracts import load_namespace
    from manuscript_guard.impact import impact_of

    for folder, words in (("", "The main text's data were held apart."),
                          ("supplementary/", "The supplement's data were held apart.")):
        (project / "manuscript" / f"{folder}methods.md").write_text(
            f"# Supplementary methods\n\n{words}\n" if folder else f"# Methods\n\n{words}\n",
            encoding="utf-8")  # fmt: skip
    loaded = load_project(project)[0]
    items = {item["sentences"][0]["text"]: item for item in _methods(produced(project))}
    _append(project, [
        Decision("2026-10-28T09:00:00+09:00", "Ada Example", item["id"], "methods",
                 item["title"], "ok", "", digest_of(item), "b")
        for item in (items["The main text's data were held apart."],
                     items["The supplement's data were held apart."])
    ])  # fmt: skip
    _namespace, results, literature, _ = load_namespace(loaded)
    main_text = impact_of(loaded, results, literature, project / "manuscript" / "methods.md")
    title = items["The main text's data were held apart."]["title"]
    assert main_text.answers == [f"Ada Example on {title!r} (ok, 2026-10-28T09:00:00+09:00)"]


def test_impact_lists_a_supplements_answers_for_the_supplement_and_not_for_its_namesake(
    project: Path,
) -> None:
    """F17 of the Known-gaps triage: a cited sentence or a value recorded its file's name
    alone, so an answer on a cited sentence of `supplementary/main.md` was listed for
    `main.md`, and answers on a cited sentence and a value of `main.md` for
    `supplementary/main.md`. Each sentence records its path too, as `file`, which is no part
    of the item's digest, and `impact` matches by it."""
    from manuscript_guard.checking.store import Decision, _append
    from manuscript_guard.cli import load_project
    from manuscript_guard.contracts import load_namespace
    from manuscript_guard.impact import impact_of

    (project / "manuscript" / "supplementary" / "main.md").write_text(
        "# Supplementary methods\n\nThe supplement's data were held apart.\n\n"
        "# Supplementary notes\n\n"
        "The signal was first described in older adults [@fictionalClassSignal2019].\n",
        encoding="utf-8")  # fmt: skip
    document = produced(project)
    claim = next(item for item in only(document, "claim")
                 if item["title"].startswith("The signal was first described in older adults"))
    method = next(item for item in _methods(document)
                  if item["sentences"][0]["text"] == "The supplement's data were held apart.")
    main_claim = next(item for item in only(document, "claim")
                      if item["title"].startswith("The reporting odds ratio observed here"))
    main_value = next(item for item in only(document, "literature")
                      if item["title"].endswith("lit.agency.withdrawn_estimate"))
    main_method = next(item for item in _methods(document)
                       if item["sentences"][0]["section"] == "main.md")
    assert claim["sentences"][0]["section"] == "main.md"
    assert claim["sentences"][0]["file"] == "supplementary/main.md"
    assert method["sentences"][0]["section"] == "supplementary/main.md"
    assert {s["file"] for s in main_claim["sentences"] + main_value["sentences"]} == {"main.md"}
    # The path is no part of what an answer was given on: an answer recorded before a
    # sentence held one still stands.
    for item in (claim, main_claim, main_value):
        bare = {**item, "sentences": [{k: v for k, v in s.items() if k != "file"}
                                      for s in item["sentences"]]}  # fmt: skip
        assert digest_of(bare) == digest_of(item)
    assert {s["section"] for s in main_claim["sentences"] + main_value["sentences"]} == {
        "main.md"}  # fmt: skip
    answered = (claim, method, main_claim, main_value, main_method)
    _append(project, [
        Decision("2026-10-28T09:00:00+09:00", "Ada Example", item["id"], item["group"],
                 item["title"], "ok", "", digest_of(item), "b") for item in answered
    ])  # fmt: skip
    loaded = load_project(project)[0]
    _namespace, results, literature, _ = load_namespace(loaded)

    def listed(*items: dict) -> list[str]:
        return [f"Ada Example on {item['title']!r} (ok, 2026-10-28T09:00:00+09:00)"
                for item in items]  # fmt: skip

    manuscript = project / "manuscript"
    main_text = impact_of(loaded, results, literature, manuscript / "main.md")
    assert main_text.answers == listed(main_claim, main_value, main_method)
    supplement = impact_of(loaded, results, literature, manuscript / "supplementary" / "main.md")
    assert supplement.answers == listed(claim, method)


def test_impact_lists_no_answer_on_a_project_s_own_item(project: Path) -> None:
    """DESIGN.md, Known gaps, "`impact` does not read a project's own items": it reads the
    items the toolkit makes, and the commands that send or count a round merge
    `checks/items.json` in. So an answer on one of its items is listed for no file, with a
    `file` in its sentence or with a `section` alone (round 1 of #1041: the entry said such a
    sentence was matched by its file's name)."""
    import json

    from manuscript_guard.checking.store import Decision, _append
    from manuscript_guard.cli import _checking_items, load_project
    from manuscript_guard.contracts import load_namespace
    from manuscript_guard.impact import impact_of

    own = [
        {"id": "own-1", "group": "own", "title": "A claim of the project's own",
         "sentences": [{"text": "The signal was first described in older adults.",
                        "section": "main.md"}]},
        {"id": "own-2", "group": "own", "title": "Another, with its path",
         "sentences": [{"text": "The signal held in the sensitivity analysis.",
                        "section": "main.md", "file": "main.md"}]},
    ]
    (project / "checks").mkdir(exist_ok=True)
    (project / "checks" / "items.json").write_text(
        json.dumps({"schema": "manuscript-guard/checking/1", "title": "this project's own",
                    "groups": [{"id": "own", "title": "The project's own claims",
                                "ask": "Does the source say this?", "seconds": 30}],
                    "items": own}), encoding="utf-8")  # fmt: skip
    loaded = load_project(project)[0]
    built = {item["id"]: item for item in _checking_items(loaded, None).items}
    assert {"own-1", "own-2"} <= set(built), "`checker build` asks the project's own items"
    toolkit = next(item for item in only(produced(project), "claim"))
    _append(project, [
        Decision("2026-10-28T09:00:00+09:00", "Ada Example", item["id"], item["group"],
                 item["title"], "ok", "", digest_of(item), "b")
        for item in (built["own-1"], built["own-2"], toolkit)
    ])  # fmt: skip
    _namespace, results, literature, _ = load_namespace(loaded)
    found = impact_of(loaded, results, literature, project / "manuscript" / "main.md")
    assert found.answers == [
        f"Ada Example on {toolkit['title']!r} (ok, 2026-10-28T09:00:00+09:00)"]


def test_a_projects_own_methods_group_is_refused_by_build_and_read_by_import_and_status(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A project that declared a group `methods` before the toolkit had one: `build` says to
    rename it; `import` and `status` read it as they did, and leave the toolkit's out."""
    from manuscript_guard.cli import _checking_items, load_project, main

    path = write_items(project)
    document = json.loads(path.read_text(encoding="utf-8"))
    document["groups"][1]["id"] = "methods"
    document["items"][1]["group"] = "methods"
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(ItemsError, match="declares the group 'methods'.*Rename the project's"):
        _checking_items(load_project(project)[0], None, build=True)
    assert main(["checker", "build", str(project), "--for", "Ada Example"]) == 2
    items = _checking_items(load_project(project)[0], None)
    assert [item["id"] for item in items.items if item["group"] == "methods"] == ["claim-1"]
    sent = answers_for(items, by="Ada Example", statuses={"claim-1": "ok"})
    capsys.readouterr()
    assert main(["checker", "import", str(project), "--answers",
                 str(_send(project, "own.json", sent))]) == 0  # fmt: skip
    said = capsys.readouterr().out
    assert "1 decision(s) recorded for Ada Example" in said, said
    assert "methods: the toolkit's" in said and "declares that group itself" in said
    assert main(["checker", "status", str(project)]) == 0
    assert "Ada Example: 1 ok" in capsys.readouterr().out


def test_a_group_may_not_list_an_answer_twice(project: Path) -> None:
    path = write_items(project)
    document = json.loads(path.read_text(encoding="utf-8"))
    document["items"][1]["group"] = "claim"
    document["groups"][1]["answers"] = [{"status": "ok", "label": "Yes"}, {"status": "ok"}]
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(ItemsError, match="lists the answer 'ok' twice"):
        load_items(project, path)


def test_a_results_file_that_does_not_parse_leaves_out_the_methods_alone(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The Methods bind the results; a fragment that cannot be read takes the group out of the
    round with a line naming it, and every verb goes on with the rest, as on main."""
    from manuscript_guard.cli import _checking_items, load_project, main

    (project / "results" / "broken.json").write_text("{ not json", encoding="utf-8")
    items = _checking_items(load_project(project)[0], None)
    assert not [item for item in items.items if item["group"] == "methods"]
    assert "methods" in items.unavailable and "broken.json" in items.unavailable["methods"]
    capsys.readouterr()
    for verb in (["build", "--for", "Ada Example"], ["status"]):
        assert main(["checker", verb[0], str(project), *verb[1:]]) == 0
        said = capsys.readouterr().err
        assert "methods: the Methods could not be read" in said and "broken.json" in said, said


def test_a_bare_answer_already_recorded_is_passed_over_not_refused(tmp_path: Path) -> None:
    """One written before import asked for a note, and imported again with the rest of its
    file, is skipped as the rest is."""
    from manuscript_guard.checking.store import Decision, _append

    path = write_items(tmp_path)
    items = load_items(tmp_path, path)
    lit = items.items[0]
    _append(tmp_path, [Decision("2026-10-08T09:00:00", "A Person", lit["id"], "literature",
                                lit["title"], "wrong", "", lit["digest"], "b1")])  # fmt: skip
    sent = answers_for(items, by="A Person", statuses={lit["id"]: "wrong"})
    sent["answers"][0]["note"] = ""
    brought = import_answers(tmp_path, _send(tmp_path, "again.json", sent), items)
    assert brought.skipped == 1 and brought.refused == ()


def test_answers_about_methods_that_could_not_be_read_are_refused_with_why(
    project: Path,
) -> None:
    from manuscript_guard.cli import _checking_items, load_project

    items = _checking_items(load_project(project)[0], None)
    method = [item for item in items.items if item["group"] == "methods"][2]
    (project / "manuscript" / "notes.md").write_bytes("# Methods\n\nCafé.\n".encode("cp1252"))
    now = _checking_items(load_project(project)[0], None)
    sent = {
        "schema": "manuscript-guard/checking-answers/1", "by": "Ada Example", "bundle": "x",
        "answers": [
            {"id": method["id"], "group": "methods", "digest": method["digest"],
             "status": "ok", "title": method["title"]},
            {"id": method["id"], "digest": method["digest"], "status": "code",
             "note": "the interval", "title": "an older page's answer"},
        ],
    }  # fmt: skip
    brought = import_answers(project, _send(project, "m.json", sent), now)
    assert brought.unknown == () and brought.recorded == ()
    assert [why.split(":")[0] for _called, why in brought.refused] == [
        "the Methods could not be read"] * 2
    assert all("notes.md" in why for _called, why in brought.refused)


def test_a_cross_reference_renumbered_stales_the_methods_answers_that_cite_it(
    project: Path,
) -> None:
    main_md = project / "manuscript" / "main.md"
    _edit(main_md, "S2 describes the model as it was fitted.",
          "S2 describes the model as fitted, and {{ref.figure.forest}} shows it.")  # fmt: skip

    def adjusted() -> dict:
        return next(item for item in _methods(produced(project))
                    if item["facts"][0][1] == "adjusted")  # fmt: skip

    before = adjusted()
    _edit(main_md, "{{figure.forest}}\n", "")
    supplement = project / "manuscript" / "supplementary" / "S1_code_lists.md"
    supplement.write_text(supplement.read_text(encoding="utf-8") + "\n{{figure.forest}}\n",
                          encoding="utf-8")  # fmt: skip
    after = adjusted()
    assert "and Figure S1 shows it." in after["sentences"][0]["text"]
    assert after["id"] == before["id"] and digest_of(after) != digest_of(before)


def test_a_steps_script_that_is_not_there_is_said_by_build(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from manuscript_guard.cli import main

    (project / "analysis" / "01_disproportionality.py").unlink()
    assert main(["checker", "build", str(project), "--for", "Ada Example"]) == 0
    said = capsys.readouterr().out
    assert ("methods: analysis/01_disproportionality.py, where the run recorded step(s) ror, ci, "
            "signal, adjusted, controls, is not there, so no code is shown for them") in said, said


def test_impact_says_when_the_methods_could_not_be_read(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from manuscript_guard.checking.store import Decision, _append
    from manuscript_guard.cli import load_project
    from manuscript_guard.contracts import load_namespace
    from manuscript_guard.impact import impact_of

    loaded = load_project(project)[0]
    _namespace, results, literature, _ = load_namespace(loaded)
    _append(project, [Decision("2026-10-28T09:00:00+09:00", "Ada Example", "x", "methods",
                               "a Methods text", "ok", "", "0" * 16, "b")])  # fmt: skip
    (project / "results" / "broken.json").write_text("{ not json", encoding="utf-8")
    capsys.readouterr()
    impact_of(loaded, results, literature, project / "manuscript" / "main.md")
    said = capsys.readouterr().err
    assert "not read, so no answer on a Methods item is listed" in said, said
    assert "broken.json" in said


# --------------------------------------------------------------------- the recap (Task 1, PR 3)
#
# `checker recap` writes `checks/recap.md` from the record, the register and the items as the
# project has them now, and `--check` makes it again and names the first line that differs.
# Its footer carries the head of a hash chain over the record, so a row edited, deleted or
# moved after a recap was made shows against it.


def _by_group(page: dict, statuses: dict[str, str]) -> dict[str, str]:
    """Each item of a page answered by its group's status, where the group has one."""
    return {item["id"]: statuses[item["group"]] for item in page["items"]
            if item["group"] in statuses}  # fmt: skip


def _round(project: Path) -> tuple[dict, dict]:
    """Ada says ok to the literature and the references and `code` to the Methods; Blaise
    says wrong to the literature and is not sure of the cited sentences. Each from the page
    built for them. The example is taken as it stood before it cited a work by its DOI, whose
    items the counts below were written for."""
    from manuscript_guard.cli import main

    before_the_example_cited_a_doi(project)
    assert main(["checker", "build", str(project), "--all"]) == 0
    ada = _page(project / "checks" / "check-ada-example.html")
    blaise = _page(project / "checks" / "check-blaise-sample.html")
    files = [
        _send(project, "a.json", _saved(ada, _by_group(ada, {
            "literature": "ok", "methods": "code", "reference": "ok"}))),
        _send(project, "b.json", _saved(blaise, _by_group(blaise, {
            "literature": "wrong", "claim": "unsure"}))),
    ]  # fmt: skip
    assert main(["checker", "import", str(project), "--answers", *map(str, files)]) == 0
    return ada, blaise


def _recap(project: Path) -> str:
    return (project / "checks" / "recap.md").read_text(encoding="utf-8")


def _rewrite(project: Path, change) -> None:
    """The record, its data rows changed by `change`, written back byte for byte otherwise."""
    path = project / "checks" / "decisions.csv"
    header, *rows = path.read_bytes().decode("utf-8").splitlines(keepends=True)
    path.write_bytes((header + "".join(change(rows))).encode("utf-8"))


def _later(page: dict, statuses: dict[str, str]) -> dict:
    """An answers file from `page` given an hour after `_saved`'s."""
    document = _saved(page, statuses)
    for answer in document["answers"]:
        answer["at"] = "2026-10-28T10:00:00+09:00"
    return document


def test_a_recap_made_twice_of_one_record_is_the_same_bytes(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Nothing in a recap says when it was made, so the same record and the same manuscript
    give the same file; and `--check` finds it as it is."""
    from manuscript_guard.cli import main

    _round(project)
    assert main(["checker", "recap", str(project)]) == 0
    first = (project / "checks" / "recap.md").read_bytes()
    assert main(["checker", "recap", str(project)]) == 0
    assert (project / "checks" / "recap.md").read_bytes() == first
    capsys.readouterr()
    assert main(["checker", "recap", str(project), "--check"]) == 0
    assert "give it as it is: 19 row(s)" in capsys.readouterr().out
    assert "- Earlier recap: none" in first.decode("utf-8")
    assert b"\r" not in first


@pytest.mark.parametrize(
    "change",
    [
        # A note rewritten: what Blaise said is not what the record says now.
        lambda rows: [*rows[:-1], rows[-1].replace("the source says otherwise", "it is fine")],
        lambda rows: rows[:-1],
        # Two rows swapped, every word of the record kept.
        lambda rows: [rows[1], rows[0], *rows[2:]],
    ],
    ids=["a row edited", "a row deleted", "a pair moved"],
)
def test_check_names_the_first_line_a_changed_record_gives_otherwise(
    project: Path, capsys: pytest.CaptureFixture[str], change
) -> None:
    from manuscript_guard.cli import main

    _round(project)
    assert main(["checker", "recap", str(project)]) == 0
    before = _recap(project)
    rows = _rows(project)
    _rewrite(project, change)
    assert _rows(project) != rows
    capsys.readouterr()
    assert main(["checker", "recap", str(project), "--check"]) == 1
    out = capsys.readouterr().out
    found = re.search(r"line (\d+) differs", out)
    assert found, out
    assert f"  the file: {before.split(chr(10))[int(found[1]) - 1]}" in out, out
    assert "a row among them was edited, deleted or moved since it was made" in out, out
    # `--check` writes nothing.
    assert _recap(project) == before


def test_check_says_rows_were_added_since_where_the_first_are_the_recaps(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A later import is no edit: the record's first rows still give the head the recap
    records, and `--check` says to make the recap again."""
    from manuscript_guard.cli import main

    ada, _ = _round(project)
    assert main(["checker", "recap", str(project)]) == 0
    claim = next(item["id"] for item in ada["items"] if item["group"] == "claim")
    later = _send(project, "a2.json", _later(ada, {claim: "ok"}))
    assert main(["checker", "import", str(project), "--answers", str(later)]) == 0
    capsys.readouterr()
    assert main(["checker", "recap", str(project), "--check"]) == 1
    out = capsys.readouterr().out
    assert "1 row(s) were added to the record since; its first 19 are those" in out, out


def test_a_recap_names_the_earlier_one_and_whether_the_record_still_begins_with_it(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from manuscript_guard.cli import main

    ada, _ = _round(project)
    assert main(["checker", "recap", str(project)]) == 0
    head = re.search(r"chain head `([0-9a-f]{64})`", _recap(project))[1]
    claim = next(item["id"] for item in ada["items"] if item["group"] == "claim")
    later = _send(project, "a2.json", _later(ada, {claim: "ok"}))
    assert main(["checker", "import", str(project), "--answers", str(later)]) == 0
    assert main(["checker", "recap", str(project)]) == 0
    text = _recap(project)
    assert (f"- Earlier recap: 19 row(s), chain head `{head}`; the first 19 row(s) of the "
            "record still give it") in text
    # Made again of the same record, it names the same earlier recap.
    assert main(["checker", "recap", str(project)]) == 0
    assert _recap(project) == text
    _rewrite(project, lambda rows: [rows[1], rows[0], *rows[2:]])
    capsys.readouterr()
    assert main(["checker", "recap", str(project)]) == 0
    assert "the record's first rows no longer give it" in capsys.readouterr().out
    assert "- Earlier recap: 20 row(s), chain head `" in _recap(project)
    assert "of the record do not give it: a row among them was edited" in _recap(project)


def test_the_chain_is_the_one_its_definition_gives(project: Path) -> None:
    """h0 is the SHA-256 of `manuscript-guard/decisions-chain/1`; each next head the SHA-256 of
    the head before it, in hex, and the row's canonical JSON."""
    import hashlib

    from manuscript_guard.checking.recap import canonical, chain, record_rows

    _round(project)
    rows = record_rows(project)
    fields = {"when", "by", "id", "group", "title", "status", "note", "digest", "bundle"}
    assert len(rows) == 19 and set(rows[0]) == fields
    seed = hashlib.sha256(b"manuscript-guard/decisions-chain/1").hexdigest()
    head = seed
    for row in rows:
        head = hashlib.sha256((head + canonical(row)).encode("utf-8")).hexdigest()
    assert chain(rows)[-1] == head
    assert chain([]) == [seed]


def test_the_recap_says_what_its_chain_shows_and_claims_no_signature(project: Path) -> None:
    """Decision of 2026-10-28: tamper-evident by a hash chain, unsigned; never "certified",
    and "signed" only to say that nothing is."""
    from manuscript_guard.checking.recap import PUBLISHER_TITLE, TAMPER
    from manuscript_guard.cli import main

    _round(project)
    assert main(["checker", "recap", str(project)]) == 0
    for text in (_recap(project), TAMPER):
        assert "tamper-evident by a hash chain, unsigned" in text
        assert "certif" not in text.casefold()
        assert re.findall(r"\b\w*signed\b", text) == ["unsigned", "signed"], text
        assert "nothing in it is signed" in text
        assert "It does not show a rewrite of the record" in text
        assert "which page, not who answered" in text
    assert PUBLISHER_TITLE not in _recap(project)


def _section(text: str, heading: str) -> str:
    return text.split(f"## {heading}\n")[1].split("\n## ")[0]


def test_the_recap_lists_each_change_asked_for_with_its_sentence_or_its_steps(
    project: Path,
) -> None:
    from manuscript_guard.cli import main

    _round(project)
    assert main(["checker", "recap", str(project)]) == 0
    text = _recap(project)
    wanted = _section(text, "Changes asked for in the manuscript")
    assert "- **2.6 — lit.background.class_ror** (literature): Blaise Sample, " in wanted
    assert '  - main.md:113: "The reporting odds ratio observed here exceeds' in wanted
    code = _section(text, "Changes asked for in the code")
    assert ("- **signal**, at main.md:53: Ada Example, 2026-10-28T09:00:00+09:00: the source "
            "says otherwise") in code, code
    still = _section(text, "Still open")
    assert ("disagreement on **2.6 — lit.background.class_ror**: Ada Example says ok; Blaise "
            "Sample says wrong") in still, still
    assert "(claim): Blaise Sample, " in still
    assert "| Ada Example | 5 | 0 | 8 | 0 | 0 | 0 |" in text
    assert "| Blaise Sample | 0 | 3 | 0 | 3 | 0 | 0 |" in text
    row = next(line for line in text.splitlines() if "| methods | signal:" in line)
    assert row.endswith("| — | Ada Example: code | — | on 2026-11-10 |"), row
    assert "References: 2 item(s); 2 verified by at least one person, 0 flagged, 0 not " in text
    assert "Authors: 2 item(s); 0 verified by at least one person" in text


def test_an_answer_about_an_earlier_version_reaches_the_recap_with_its_note(
    project: Path,
) -> None:
    """Decision 3 (a): stale answers count for nothing, and their notes reach the recap."""
    from manuscript_guard.cli import main

    _round(project)
    _edit(project / "manuscript" / "main.md", "the classical criterion", "the usual criterion")
    assert main(["checker", "recap", str(project)]) == 0
    text = _recap(project)
    gone = _section(text, "Said of a version of an item that is gone")
    assert "- [code] **signal: A signal was defined by the classical criterion" in gone, gone
    assert "Ada Example, 2026-10-28T09:00:00+09:00: the source says otherwise" in gone
    assert "| Ada Example | 5 | 0 | 7 | 0 | 1 | 0 |" in text
    row = next(line for line in text.splitlines() if "| methods | signal:" in line)
    assert row.endswith("| — | — | Ada Example | text changed since 2026-11-10 |"), row
    assert "**signal**" not in _section(text, "Changes asked for in the code")


def test_a_claimed_answer_is_marked_in_the_recap(project: Path) -> None:
    """An answers file from no page in the register is recorded under the name it gives,
    and the recap says so wherever that name stands."""
    from manuscript_guard.cli import main

    assert main(["checker", "build", str(project), "--for", "Ada Example"]) == 0
    first = _page(project / "checks" / "check-ada-example.html")["items"][0]
    claimed = _send(project, "c.json", {
        "schema": "manuscript-guard/checking-answers/1", "bundle": "made-up", "by": "Cy Stranger",
        "answers": [{"id": first["id"], "digest": first["digest"], "status": "ok",
                     "title": first["title"], "at": "2026-10-28T09:00:00+09:00"}],
    })  # fmt: skip
    assert main(["checker", "import", str(project), "--answers", str(claimed)]) == 0
    assert main(["checker", "recap", str(project)]) == 0
    text = _recap(project)
    assert "| Cy Stranger (not an author in authors.yaml) | 1 | 0 | 0 | 0 | 0 | 1 |" in text
    row = next(line for line in text.splitlines() if line.startswith("| 1 |"))
    assert "| Cy Stranger (claimed; not an author in authors.yaml) |" in row, row


def test_the_publishers_copy_leaves_out_the_notes_and_is_checked_the_same_way(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from manuscript_guard.checking.recap import PUBLISHER_TITLE, earlier_for, make
    from manuscript_guard.cli import _checking_items, load_project, main

    _round(project)
    loaded = load_project(project)[0]
    made = make(loaded, _checking_items(loaded, None), earlier=earlier_for(loaded),
                publisher=True)  # fmt: skip
    assert made.text.startswith(PUBLISHER_TITLE + "\n")
    assert "the source says otherwise" not in made.text
    assert "## Verification, item by item" in made.text
    copy = project / "copy.md"
    copy.write_text(made.text, encoding="utf-8")
    capsys.readouterr()
    assert main(["checker", "recap", str(project), "--check", str(copy)]) == 0
    copy.write_text(made.text.replace("| Ada Example | 5 |", "| Ada Example | 6 |"), "utf-8")
    assert main(["checker", "recap", str(project), "--check", str(copy)]) == 1
    assert "  the file: | Ada Example | 6 |" in capsys.readouterr().out
    assert main(["checker", "status", str(project), "--check"]) == 2
    assert main(["checker", "recap", str(project), "--check", str(project / "none.md")]) == 2


_ATTESTED_HELD = "the ledger, the attested values and the references, as `approve`"


def _as_made_before(text: str, project: Path) -> str:
    """The recap `text` as it was written before the attested values were in the digest: the
    other sentence, the digest without them, and the root digest over that one."""
    from manuscript_guard.checking import recap
    from manuscript_guard.cli import _checking_items, load_project
    from manuscript_guard.gates.review import document_digest

    loaded = load_project(project)[0]
    made = recap.make(loaded, _checking_items(loaded, None), earlier=recap.earlier_in(text),
                      publisher=text.startswith(recap.PUBLISHER_TITLE), attested=False)
    old = document_digest(loaded, attested=False)
    now = document_digest(loaded)
    roots = [re.search(r"^- Root digest: `([0-9a-f]{64})`", one, re.MULTILINE)[1]
             for one in (text, made.text)]
    expected = (text.replace(now, old).replace(roots[0], roots[1])
                .replace(_ATTESTED_HELD, "the ledger and the references, as `approve`"))
    assert made.text == expected and roots[0] != roots[1]
    return expected


@pytest.mark.parametrize("publisher", [False, True], ids=["the authors'", "the publisher's"])
def test_a_recap_from_before_the_attested_values_were_held_to_is_still_checked(
    project: Path, capsys: pytest.CaptureFixture[str], publisher: bool
) -> None:
    """Round 1 of #1389: the footer's sentence was reworded, and a recap already in a journal's
    pack is compared byte for byte, so none could be checked again. One that says its digest is
    without the attested values is made again without them, and what that leaves out is said. A
    line of it edited by hand is still found, and so is an attested value corrected since, by
    the answers about it."""
    from manuscript_guard.checking.recap import earlier_for, make
    from manuscript_guard.cli import _checking_items, load_project, main

    _round(project)
    loaded = load_project(project)[0]
    text = make(loaded, _checking_items(loaded, None), earlier=earlier_for(loaded),
                publisher=publisher).text  # fmt: skip
    assert _ATTESTED_HELD in text
    sent = project / "sent.md"
    before = _as_made_before(text, project)
    sent.write_text(before, encoding="utf-8")
    capsys.readouterr()
    assert main(["checker", "recap", str(project), "--check", str(sent)]) == 0
    assert "holds no value of literature/attested.yaml" in capsys.readouterr().out
    sent.write_text(text, encoding="utf-8")
    assert main(["checker", "recap", str(project), "--check", str(sent)]) == 0
    assert "attested.yaml" not in capsys.readouterr().out
    # The one sentence in place of the other is an edit by hand, either way.
    held, without = _ATTESTED_HELD, "the ledger and the references, as `approve`"
    for swapped in (text.replace(held, without), before.replace(without, held)):
        sent.write_text(swapped, encoding="utf-8")
        assert main(["checker", "recap", str(project), "--check", str(sent)]) == 1
    sent.write_text(before.replace("| Ada Example | 5 |", "| Ada Example | 6 |"), "utf-8")
    assert main(["checker", "recap", str(project), "--check", str(sent)]) == 1
    capsys.readouterr()
    attested = project / "literature" / "attested.yaml"
    attested.write_text(attested.read_text(encoding="utf-8").replace(
        'value: 41200\n    display: "41 200"', 'value: 14200\n    display: "14 200"'),
        encoding="utf-8")  # fmt: skip
    sent.write_text(before, encoding="utf-8")
    assert main(["checker", "recap", str(project), "--check", str(sent)]) == 1
    at = int(re.search(r"line (\d+) differs", capsys.readouterr().out)[1])
    assert at < before.split("\n").index("## The record this was made from")


def test_the_recap_of_a_paper_with_no_attested_value_reads_as_it_did(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Round 1 of #1389: nothing was added to its digest, and its words say so. The sentence
    here is the one every recap had, letter for letter."""
    from manuscript_guard.cli import main

    source = project / "manuscript" / "main.md"
    text = source.read_text(encoding="utf-8")
    source.write_text(text.replace("{{lit.agency.withdrawn_estimate}}", "an unknown number of"),
                      encoding="utf-8")  # fmt: skip
    (project / "literature" / "attested.yaml").unlink()
    _round(project)
    assert main(["checker", "recap", str(project)]) == 0
    assert ("` (the prose, the results, the ledger and the references, as `approve` and `build` "
            "digest them)\n") in _recap(project)
    capsys.readouterr()
    assert main(["checker", "recap", str(project), "--check"]) == 0
    assert "attested" not in capsys.readouterr().out


# --------------------------------------------------------------- round 1 of #465, the recap


def _claimed(project: Path, name: str, by: str, items: list[dict], status: str = "ok",
             note: str = "") -> Path:  # fmt: skip
    """An answers file from no registered page, under the name `by`."""
    return _send(project, name, {
        "schema": "manuscript-guard/checking-answers/1", "bundle": "made-up", "by": by,
        "answers": [{"id": item["id"], "digest": item["digest"], "status": status,
                     "title": item["title"], "note": note, "at": "2026-10-28T09:00:00+09:00"}
                    for item in items],
    })  # fmt: skip


def test_check_says_the_earlier_recaps_line_is_read_from_the_file_and_not_verified(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Round 1 of #465: nothing outside the file holds the line naming the earlier recap, so
    `--check` takes it as the file gives it, and says so, whether the rest matches or not."""
    from manuscript_guard.cli import main

    ada, _ = _round(project)
    assert main(["checker", "recap", str(project)]) == 0
    claim = next(item["id"] for item in ada["items"] if item["group"] == "claim")
    later = _send(project, "a2.json", _later(ada, {claim: "ok"}))
    assert main(["checker", "import", str(project), "--answers", str(later)]) == 0
    assert main(["checker", "recap", str(project)]) == 0
    recap = project / "checks" / "recap.md"
    text = recap.read_text(encoding="utf-8")
    line = next(one for one in text.splitlines() if one.startswith("- Earlier recap: 19 row"))
    recap.write_text(text.replace(line, "- Earlier recap: none"), encoding="utf-8")
    capsys.readouterr()
    assert main(["checker", "recap", str(project), "--check"]) == 0
    out = capsys.readouterr().out
    assert ("the earlier recap's head (none) is read from this file and not verified: --check "
            "takes that line as the file gives it") in out, out
    _rewrite(project, lambda rows: rows[:-1])
    assert main(["checker", "recap", str(project), "--check"]) == 1
    assert "is read from this file and not verified" in capsys.readouterr().out


def test_each_spelling_of_a_name_is_counted_as_checker_status_counts_it(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Rounds 1 and 2 of #465: the record keeps a name as written, and `checker status` takes
    each person's latest answer by it. "Jane Doe" says ok on an item and "jane doe" then says
    wrong on it: two rows, each with its own answer, as the item table and the flags have it.
    Merged by folded name, one row counted both as current answers."""
    from manuscript_guard.checking.recap import flags_of
    from manuscript_guard.cli import _checking_items, load_project, main

    assert main(["checker", "build", str(project), "--for", "Ada Example"]) == 0
    first = _page(project / "checks" / "check-ada-example.html")["items"][0]
    files = [_claimed(project, "j1.json", "Jane Doe", [first]),
             _claimed(project, "j2.json", "jane doe", [first], "wrong", "not so")]  # fmt: skip
    for one in files:
        assert main(["checker", "import", str(project), "--answers", str(one)]) == 0
    assert main(["checker", "recap", str(project)]) == 0
    text = _recap(project)
    rows = [line for line in text.splitlines() if line.casefold().startswith("| jane doe")]
    assert rows == ["| Jane Doe (not an author in authors.yaml) | 1 | 0 | 0 | 0 | 0 | 1 |",
                    "| jane doe (not an author in authors.yaml) | 0 | 1 | 0 | 0 | 0 | 1 |"], rows
    assert "two spellings of one name are two rows" in text
    row = next(line for line in text.splitlines() if line.startswith("| 1 |"))
    assert "| Jane Doe (claimed; not an author in authors.yaml) | jane doe (claimed; " in row
    loaded = load_project(project)[0]
    assert [f.by for f in flags_of(project, _checking_items(loaded, None))] == ["jane doe"]


def test_a_register_that_cannot_be_read_stops_the_recap_with_a_message(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Round 1 of #465: `checks/bundles.csv` saved by a spreadsheet in cp1252 raised a
    traceback from `checker recap`."""
    from manuscript_guard.cli import main

    _round(project)
    register = project / "checks" / "bundles.csv"
    register.write_bytes(register.read_bytes() + "José".encode("cp1252") + b",x\n")
    capsys.readouterr()
    assert main(["checker", "recap", str(project)]) == 2
    err = capsys.readouterr().err
    assert "checks/bundles.csv cannot be read" in err, err


def test_a_note_s_line_endings_are_chained_as_lf(project: Path, capsys) -> None:
    """Round 1 of #465: a checkout that writes CRLF turns a line break inside a quoted note
    into CRLF; the row is the same row, and `--check` finds the recap as it is."""
    from manuscript_guard.cli import main

    assert main(["checker", "build", str(project), "--for", "Ada Example"]) == 0
    first = _page(project / "checks" / "check-ada-example.html")["items"][0]
    note = _claimed(project, "n.json", "Cy Stranger", [first], "wrong", "two" + chr(10) + "lines")
    assert main(["checker", "import", str(project), "--answers", str(note)]) == 0
    assert main(["checker", "recap", str(project)]) == 0
    path = project / "checks" / "decisions.csv"
    lf = path.read_bytes()
    assert b"two\nlines" in lf
    path.write_bytes(lf.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    capsys.readouterr()
    assert main(["checker", "recap", str(project), "--check"]) == 0, capsys.readouterr().out


def test_a_header_naming_a_column_twice_is_refused_by_the_chain(
    tmp_path: Path,
) -> None:
    """F17 of the Known-gaps triage: the chain reads a row as the CSV reader maps it to the
    header, so of two `note` columns the last cell was kept, and an edit to the first left
    the head as it was. Such a record is refused, naming the column; with each column once
    it is read."""
    from manuscript_guard.checking.recap import RecapError, chain, record_rows

    path = tmp_path / "checks" / "decisions.csv"
    path.parent.mkdir()
    row = "2026-10-08T09:00:00,A Person,lit-1,literature,t,wrong,it says 17.4,0123456789abcdef,b1"
    path.write_text("when,by,id,group,title,status,note,digest,bundle,note,when\n"
                    f"{row},kept,later\n", encoding="utf-8")  # fmt: skip
    with pytest.raises(RecapError, match="its header names `note`, `when` more than once, and "
                       "the chain reads one cell under each column"):  # fmt: skip
        record_rows(tmp_path)
    # The other side: each column once.
    path.write_text(f"when,by,id,group,title,status,note,digest,bundle\n{row}\n",
                    encoding="utf-8")  # fmt: skip
    rows = record_rows(tmp_path)
    assert [one["note"] for one in rows] == ["it says 17.4"] and len(chain(rows)) == 2


def test_a_recap_names_no_absolute_path(project: Path) -> None:
    """Round 1 of #465: a `methods.lock` that cannot be read put its whole path into the
    recap, which then differed from one machine to the next."""
    from manuscript_guard.cli import main

    _round(project)
    (project / "methods.lock").unlink()
    (project / "methods.lock").mkdir()
    assert main(["checker", "recap", str(project)]) == 0
    text = _recap(project)
    said = next(line for line in text.splitlines() if "could not be read against" in line)
    assert "methods.lock" in said
    for root in (str(project), str(project.resolve()), project.as_posix()):
        assert root not in text and root.replace(chr(92), chr(92) * 2) not in text, said


def test_a_backslash_before_a_bar_in_a_cell_is_kept() -> None:
    """Round 1 of #465: `a\\|b` was written `a\\\\|b`, which a table reads as a backslash
    and a column's end."""
    from manuscript_guard.checking.recap import _cell

    back = chr(92)
    assert _cell(f"a{back}|b") == f"a{back * 3}|b"
    assert _cell("a|b") == f"a{back}|b"
    assert _cell(f"a{back}b") == f"a{back}b"


def test_check_refuses_a_folder_and_reads_a_relative_file_under_the_project(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch
) -> None:
    """Round 1 of #465: `--check <project>` took the folder for the file, and a relative file
    was read from the working folder."""
    from manuscript_guard.cli import main

    _round(project)
    assert main(["checker", "recap", str(project)]) == 0
    capsys.readouterr()
    assert main(["checker", "recap", str(project), "--check", str(project / "checks")]) == 2
    assert "is a folder, and --check takes a recap file" in capsys.readouterr().err
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    (project / "copy.md").write_bytes((project / "checks" / "recap.md").read_bytes())
    assert main(["checker", "recap", str(project), "--check", "copy.md"]) == 0
    assert main(["checker", "recap", str(project), "--check", "checks/recap.md"]) == 0
