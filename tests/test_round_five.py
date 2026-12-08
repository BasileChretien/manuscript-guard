"""What the fifth adversarial round found, each with the case that would have caught it.

Three of the six were in code written the day before, and two of those were functions whose
docstrings promised a comparison the body never made — the recurring shape of this project,
appearing again inside the features built to close it.
"""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

import pytest
import yaml

from manuscript_guard.contracts import load_project
from manuscript_guard.gates import check_revision
from manuscript_guard.roundtrip import paragraph_slug, tag, tagged_paragraphs

PANDOC = shutil.which("pandoc") is not None
needs_pandoc = pytest.mark.skipif(not PANDOC, reason="pandoc is not installed")


def round_with(root: Path, point: dict, **extra) -> Path:
    from manuscript_guard.gates.review import file_digests

    project, _ = load_project(root)
    document = {
        "schema": "manuscript-guard/revision/1",
        "round": 1,
        "journal": "demo-journal",
        "received_on": "2026-08-05",
        "submitted_files": file_digests(project),
        "reviewers": [{"id": "reviewer-1", "points": [point]}],
        **extra,
    }
    path = root / "revision" / "round-1.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")
    return path


def codes(root: Path) -> set[str]:
    project, _ = load_project(root)
    return {f.code for f in check_revision(project, submission=True).findings}


# ---------------------------------------------------------------- 1: absent from baseline


def test_a_file_absent_from_the_baseline_is_not_verified(project: Path) -> None:
    """`submitted.get(name)` returns None for a missing key, which is never equal to a
    digest — so the comparison fell through to "verified" for any file the baseline did not
    happen to list. A claimed revision of an unlisted file passed unconditionally."""
    round_with(
        project,
        {
            "id": "1.1",
            "comment": "Revise the Methods.",
            "response": "We have revised the Methods.",
            "changed": [{"kind": "manuscript", "name": "main.md"}],
        },
        submitted_files={"decoy.md": "0" * 64},
    )
    assert "claimed-change-did-not-happen" in codes(project)


def test_an_empty_baseline_is_still_the_documented_no_baseline_case(project: Path) -> None:
    """Distinct from the above: with no baseline at all there is genuinely nothing to
    compare against, and saying so is honest. What is refused is a baseline that lists
    other files and not this one."""
    round_with(
        project,
        {
            "id": "1.1",
            "comment": "Revise the Methods.",
            "response": "Revised.",
            "changed": [{"kind": "manuscript", "name": "main.md"}],
        },
        submitted_files={},
    )
    assert "claimed-change-did-not-happen" not in codes(project)


# ---------------------------------------------------------------- 2: path containment


@pytest.mark.parametrize("name", ["../paper.yaml", "C:/Windows/win.ini", "../../etc/hosts"])
def test_a_named_artefact_must_be_inside_the_project(project: Path, name: str) -> None:
    """`Path / "C:/absolute"` discards the left side, and `..` walks out — so "does this
    figure exist" was satisfiable by naming any file on the machine."""
    round_with(
        project,
        {
            "id": "1.2",
            "comment": "Update the figure.",
            "response": "Updated.",
            "changed": [{"kind": "figure", "name": name}],
        },
    )
    assert "claimed-change-did-not-happen" in codes(project)


def test_a_real_figure_is_still_accepted(project: Path) -> None:
    round_with(
        project,
        {
            "id": "1.3",
            "comment": "Update the figure.",
            "response": "Updated.",
            "changed": [{"kind": "figure", "name": "forest.svg"}],
        },
    )
    assert "claimed-change-did-not-happen" not in codes(project)


# ---------------------------------------------------------------- 3: identifier collision


def test_two_files_with_the_same_stem_get_different_identifiers() -> None:
    """The consequence was not a confused report but silent loss: the document carried the
    same bookmark twice, and a co-author's edit to one of them was neither merged nor
    refused. `gates/review.py` had already learned this for file digests."""
    a = tag("Section A.\n", "sectionA/notes.md")
    b = tag("Section B.\n", "sectionB/notes.md")
    assert a.split("}")[0] != b.split("}")[0]


def test_an_identifier_is_a_legal_word_bookmark() -> None:
    """Word bookmark names take letters, digits and underscores, must not start with a
    digit, and are capped at 40 characters."""
    import re

    slug = paragraph_slug("some/deeply/nested/a-very-long-file-name-indeed.md")
    name = f"mg-p-{slug}-12"
    assert re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", name), name
    assert len(name) <= 40, f"{name} is {len(name)} characters"


def test_identifiers_are_unique_across_the_whole_manuscript(project: Path) -> None:
    nested = project / "manuscript" / "parts"
    nested.mkdir()
    (nested / "main.md").write_text("# Extra\n\nA paragraph.\n", encoding="utf-8")

    projekt, _ = load_project(project)
    known = tagged_paragraphs(projekt)
    assert len(known) == len(set(known)), "an identifier names one paragraph or it names none"
    # main.md, parts/main.md, and the example's two supplementary files — the round trip
    # covers the supplement too, or a co-author's edit to it comes back with nowhere to land.
    assert len({entry[0] for entry in known.values()}) == 4


# ---------------------------------------------------------------- 4: the anchored check


@needs_pandoc
def test_the_anchored_paragraph_must_actually_change(project: Path) -> None:
    """The comparison the docstring always promised. Checking that the identifier still
    resolves detects a deleted paragraph and nothing else, so a response could claim a
    revision, change something else in the same file, and the paragraph the reviewer
    objected to went untouched with the gate silent."""
    projekt, _ = load_project(project)
    known = tagged_paragraphs(projekt)
    anchor = next(iter(known))

    round_with(
        project,
        {
            "id": "1.4",
            "comment": "This paragraph is unclear.",
            "where": anchor,
            "response": "We have revised the Methods.",
            "changed": [{"kind": "manuscript", "name": "main.md"}],
        },
        submitted_paragraphs={
            name: hashlib.sha256(text.encode("utf-8")).hexdigest()
            for name, (_path, text, _at) in known.items()
        },
    )
    # Change the file, but not the paragraph the reviewer commented on.
    path = project / "manuscript" / "main.md"
    whole = path.read_text(encoding="utf-8")
    path.write_text(whole + "\n\nAn unrelated addition.\n", encoding="utf-8")

    assert "claimed-change-missed-the-point" in codes(project)


@needs_pandoc
def test_revising_the_anchored_paragraph_satisfies_it(project: Path) -> None:
    projekt, _ = load_project(project)
    known = tagged_paragraphs(projekt)
    anchor, (path, text, _start) = next(iter(known.items()))

    round_with(
        project,
        {
            "id": "1.5",
            "comment": "This paragraph is unclear.",
            "where": anchor,
            "response": "We have rewritten it.",
            "changed": [{"kind": "manuscript", "name": path.name}],
        },
        submitted_paragraphs={
            name: hashlib.sha256(body.encode("utf-8")).hexdigest()
            for name, (_p, body, _at) in known.items()
        },
    )
    whole = path.read_text(encoding="utf-8")
    path.write_text(whole.replace(text, text + " Now clarified.", 1), encoding="utf-8")

    assert "claimed-change-missed-the-point" not in codes(project)


@needs_pandoc
def test_a_copy_of_the_anchored_paragraph_left_unrevised_reads_as_unchanged(
    project: Path,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "G13 takes a surviving copy for the paragraph the
    reviewer read"): a paper that repeats the anchored paragraph word for word, with one copy
    revised, still reports it unchanged, a false alarm; with both copies revised it does not."""
    path = project / "manuscript" / "main.md"
    projekt, _ = load_project(project)
    _anchor, (_path, text, _start) = next(iter(tagged_paragraphs(projekt).items()))
    path.write_text(path.read_text(encoding="utf-8") + "\n\n" + text + "\n", encoding="utf-8")
    projekt, _ = load_project(project)
    known = tagged_paragraphs(projekt)
    copies = [name for name, (_p, body, _at) in known.items() if body == text]
    assert len(copies) == 2
    round_with(
        project,
        {
            "id": "1.5",
            "comment": "This paragraph is unclear.",
            "where": copies[0],
            "response": "We have rewritten it.",
            "changed": [{"kind": "manuscript", "name": path.name}],
        },
        submitted_paragraphs={
            name: hashlib.sha256(body.encode("utf-8")).hexdigest()
            for name, (_p, body, _at) in known.items()
        },
    )
    whole = path.read_text(encoding="utf-8")
    path.write_text(whole.replace(text, text + " Now clarified.", 1), encoding="utf-8")
    assert "claimed-change-missed-the-point" in codes(project)

    whole = path.read_text(encoding="utf-8")
    at = whole.rindex(text)
    path.write_text(whole[:at] + text + " Also clarified." + whole[at + len(text):], "utf-8")
    assert "claimed-change-missed-the-point" not in codes(project)


def _anchored_round(project: Path, known: dict, anchor: str) -> None:
    round_with(
        project,
        {
            "id": "1.6",
            "comment": "This paragraph is unclear.",
            "where": anchor,
            "response": "We have revised the Methods.",
            "changed": [{"kind": "manuscript", "name": "main.md"}],
        },
        submitted_paragraphs={
            name: hashlib.sha256(text.encode("utf-8")).hexdigest()
            for name, (_path, text, _at) in known.items()
        },
    )


@needs_pandoc
def test_an_anchor_is_found_by_its_text_when_a_paragraph_is_added_above_it(
    project: Path,
) -> None:
    """An identifier is positional. A paragraph added near the top during the revision moved
    every identifier after it on by one, the anchor named its neighbour, whose text differed,
    and the paragraph the reviewer commented on passed as revised without being touched."""
    projekt, _ = load_project(project)
    known = tagged_paragraphs(projekt)

    def shifted(name: str) -> str:
        prefix, _, index = name.rpartition("-")
        return f"{prefix}-{int(index) - 2}"

    # One whose identifier, once everything moves on a block, lands on another paragraph
    # rather than a heading, so a comparison by identifier compares two different texts.
    anchor = next(name for name in list(known)[1:] if shifted(name) in known)
    _anchored_round(project, known, anchor)

    path = project / "manuscript" / "main.md"
    first = known[next(iter(known))][1]
    whole = path.read_text(encoding="utf-8")
    path.write_text(whole.replace(first, "An added paragraph.\n\n" + first, 1), "utf-8")

    assert "claimed-change-missed-the-point" in codes(project)


@needs_pandoc
@pytest.mark.parametrize(
    "change",
    [
        "heading glued above",
        "div around it",
        "blank line gone",
        "setext heading above",
        "comment above",
        "html tag around it",
    ],
)
def test_an_anchor_is_found_by_its_text_inside_another_block(project: Path, change: str) -> None:
    """Looked for among tagged paragraphs only, the reviewed paragraph was missed once the
    revision wrote a heading straight above it, put a div round it, or dropped the blank
    line under its heading: still there, printed the same, and passed as revised."""
    path = project / "manuscript" / "main.md"
    whole = path.read_text(encoding="utf-8")
    projekt, _ = load_project(project)
    known = tagged_paragraphs(projekt)
    by_text = {text: name for name, (_path, text, _at) in known.items()}
    blocks = whole.split("\n\n")
    # A paragraph straight under a heading, so every change below has something to act on.
    index = next(
        i for i in range(1, len(blocks))
        if blocks[i - 1].startswith("#") and blocks[i].strip() in by_text
    )
    heading, paragraph = blocks[index - 1], blocks[index]
    _anchored_round(project, known, by_text[paragraph.strip()])

    replaced = {
        "heading glued above": (paragraph, "## Case definition\n" + paragraph),
        "div around it": (paragraph, '::: {custom-style="Note"}\n' + paragraph + "\n:::"),
        "blank line gone": (heading + "\n\n" + paragraph, heading + "\n" + paragraph),
        "setext heading above": (paragraph, "Aside\n=====\n" + paragraph),
        "comment above": (paragraph, "<!-- reviewer 2 asked about this -->\n" + paragraph),
        "html tag around it": (paragraph, '<div class="note">\n' + paragraph + "\n</div>"),
    }[change]
    path.write_text(whole.replace(*replaced, 1), encoding="utf-8")

    assert "claimed-change-missed-the-point" in codes(project)


@needs_pandoc
def test_a_line_starting_with_a_hash_inside_a_paragraph_revises_it(project: Path) -> None:
    """Pandoc needs a blank line above a `#` heading, so a hard-wrapped line starting with
    `#` is part of its paragraph. Read as a heading, it split the revised paragraph, the old
    text turned up as one half, and a real revision was reported as unchanged."""
    path = project / "manuscript" / "main.md"
    whole = path.read_text(encoding="utf-8")
    projekt, _ = load_project(project)
    known = tagged_paragraphs(projekt)
    anchor, (_path, paragraph, _start) = next(iter(known.items()))
    _anchored_round(project, known, anchor)

    added = paragraph + "\n#1 among the reasons was the cohort's size."
    path.write_text(whole.replace(paragraph, added, 1), encoding="utf-8")

    assert "claimed-change-missed-the-point" not in codes(project)


@needs_pandoc
@pytest.mark.parametrize(
    "added",
    [
        '\n<span class="added">\nIt is examined here for the first time.\n</span>',
        "\n<br>\nAnd more.",
    ],
)
def test_a_line_holding_an_inline_tag_inside_a_paragraph_revises_it(
    project: Path, added: str
) -> None:
    """A tag pandoc reads inline, alone on a line, is part of its paragraph. Taken for a
    block boundary, it split the revised paragraph, the old text turned up as one half, and
    the revision was reported as unchanged."""
    path = project / "manuscript" / "main.md"
    whole = path.read_text(encoding="utf-8")
    projekt, _ = load_project(project)
    known = tagged_paragraphs(projekt)
    anchor, (_path, paragraph, _start) = next(iter(known.items()))
    _anchored_round(project, known, anchor)

    path.write_text(whole.replace(paragraph, paragraph + added, 1), encoding="utf-8")

    assert "claimed-change-missed-the-point" not in codes(project)


def test_an_anchor_the_round_did_not_record_is_reported(project: Path) -> None:
    """Skipped because the baseline did not hold it, the point's revision passed unchecked."""
    projekt, _ = load_project(project)
    known = tagged_paragraphs(projekt)
    round_with(
        project,
        {
            "id": "1.7",
            "comment": "This paragraph is unclear.",
            "where": "mg-p-nowhere-999",
            "response": "We have revised the Methods.",
            "changed": [{"kind": "manuscript", "name": "main.md"}],
        },
        submitted_paragraphs={
            name: hashlib.sha256(text.encode("utf-8")).hexdigest()
            for name, (_path, text, _at) in known.items()
        },
    )
    path = project / "manuscript" / "main.md"
    path.write_text(path.read_text(encoding="utf-8") + "\n\nAn addition.\n", "utf-8")

    assert "anchor-unrecorded" in codes(project)


@needs_pandoc
def test_an_anchor_numbered_by_older_rules_is_found_by_its_text(project: Path) -> None:
    """A round opened before 0.2.13 on a source whose front matter opens with a trailing-space
    `---` holds identifiers numbered by the rules of the time. Once the space was trimmed
    during the revision, the anchor named another paragraph, and a paragraph nobody touched
    passed as revised."""
    from manuscript_guard.roundtrip import _OLD_FRONT, identified

    path = project / "manuscript" / "main.md"
    whole = path.read_text(encoding="utf-8")
    assert whole.startswith("---\n")
    path.write_text("--- \n" + whole[4:], encoding="utf-8")
    raw = path.read_text(encoding="utf-8")
    known = {
        name: (path, text, at)
        for name, text, at in identified(raw, "main.md", front=_OLD_FRONT)
    }
    tidied = whole + "\n\nAn unrelated addition.\n"
    later = {name: text for name, text, _at in identified(tidied, "main.md")}
    # One whose identifier names another paragraph once the space is gone, rather than
    # nothing, so a comparison by identifier compares two different texts.
    anchor = next(n for n, entry in known.items() if n in later and later[n] != entry[1])
    _anchored_round(project, known, anchor)

    path.write_text(tidied, encoding="utf-8")

    assert "claimed-change-missed-the-point" in codes(project)


# ---------------------------------------------------------------- 6: reviewer slugs


def test_two_spellings_of_one_reviewer_do_not_split_into_two(tmp_path: Path) -> None:
    """"Reviewer 2" and "REVIEWER 2" were two buckets and one id, which put two people's
    points under a single heading in the letter that goes to the journal."""
    from manuscript_guard.cli_review import _seeded
    from manuscript_guard.roundtrip import Comment

    def fake(_source):
        return [
            Comment(author="Reviewer 2", date="2026-08-05", text="First point."),
            Comment(author="REVIEWER 2", date="2026-08-05", text="Second point."),
        ]

    import manuscript_guard.roundtrip as rt

    saved = rt.comments_in
    rt.comments_in = fake
    try:
        reviewers = _seeded(tmp_path / "unused.docx", frozenset())
    finally:
        rt.comments_in = saved

    ids = [r["id"] for r in reviewers]
    assert len(ids) == len(set(ids)), f"two reviewers share an id: {ids}"
    assert sum(len(r["points"]) for r in reviewers) == 2
