"""G11 — the manuscript has been reviewed by a recorded panel.

The gate's severity depends on what is being built, so most tests assert both: a warning
during ordinary work and a failure for a submission. An author mid-draft must be able to
produce a document to read.
"""

from __future__ import annotations

import re
import shutil
import unicodedata
from pathlib import Path

import pytest
import yaml

from manuscript_guard.contracts import load_project
from manuscript_guard.findings import INFO
from manuscript_guard.gates import check_review, manuscript_digest, open_panel, panels
from manuscript_guard.gates.review import reading_path
from manuscript_guard.record import RecordError

PANEL_1 = Path("review") / "panel-1.yaml"
PANEL_2 = Path("review") / "panel-2.yaml"
BIOSTAT = Path("review") / "round-1" / "biostatistician.yaml"


def report_for(root: Path, *, submission: bool = False):
    project, _ = load_project(root)
    return check_review(project, submission=submission)


def codes(report) -> set[str]:
    return {f.code for f in report.findings}


def failures(report) -> set[str]:
    return {f.code for f in report.failures}


def edit_yaml(path: Path, mutate) -> None:
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    mutate(document)
    path.write_text(yaml.safe_dump(document, sort_keys=False, allow_unicode=True), encoding="utf-8")


@pytest.fixture
def project(project: Path) -> Path:
    """The example as these tests were written for: two rounds, both reading the manuscript
    as it stands.

    The example's own history has later rounds, which read revisions and supersede the two
    (see the test below). The tests here are about the gate's handling of a panel, and each
    assumes round two is the last: so their copy of the example drops every later round and
    points rounds one and two at the manuscript as it now stands, in the copy only, as
    `restamp_figure_review` does for the figure."""
    for later in (project / "review").glob("panel-*.yaml"):
        number = int(later.stem.removeprefix("panel-"))
        if number > 2:
            later.unlink()
            shutil.rmtree(project / "review" / f"round-{number}")
    digest = manuscript_digest(load_project(project)[0])
    for path in (project / "review").rglob("*.yaml"):
        text = path.read_text(encoding="utf-8")
        path.write_text(
            re.sub(r"(?m)^manuscript_sha256: [0-9a-f]{64}$", f"manuscript_sha256: {digest}", text),
            encoding="utf-8",
        )
    return project


def test_the_example_s_latest_round_reads_the_manuscript_and_supersedes_the_rest(
    built_example: Path,
) -> None:
    """The example as committed: its latest round reads the manuscript as it stands; each
    earlier record that read a file as it no longer stands is superseded rather than left
    stale, and so is each earlier round that read none of a file the manuscript has now."""
    report = report_for(built_example, submission=True)
    assert report.ok, report.render(built_example)
    review = built_example / "review"
    latest = max(int(p.stem.removeprefix("panel-")) for p in review.glob("panel-*.yaml"))
    digest = manuscript_digest(load_project(built_example)[0])
    for path in (review / f"round-{latest}").glob("*.yaml"):
        assert yaml.safe_load(path.read_text(encoding="utf-8"))["manuscript_sha256"] == digest
    earlier = {
        path
        for number in range(1, latest)
        for path in (review / f"round-{number}").glob("*.yaml")
    }
    # A record whose every file is as it read it is not stale, so nothing supersedes it: round
    # 11 read main.md and S1 as they stand. What the earlier rounds did not read, the controls'
    # S2 (PR 3 of wave 3), each round is told of as a whole, superseded too.
    from manuscript_guard.gates.review import file_digests

    now = file_digests(load_project(built_example)[0])

    def read(path: Path) -> dict:
        return yaml.safe_load(path.read_text(encoding="utf-8"))

    def current(path: Path) -> bool:
        """As the gate reads a record: by its files where it lists them, else by the
        manuscript's digest."""
        files = read(path).get("file_sha256") or {}
        if not files:
            return read(path).get("manuscript_sha256") == digest
        return all(now.get(name) == kept for name, kept in files.items())

    def missed(number: int) -> bool:
        """Whether a round that lists its files read none of a file the manuscript has now."""
        listed = [set(read(path).get("file_sha256") or {})
                  for path in (review / f"round-{number}").glob("*.yaml")]  # fmt: skip
        return any(listed) and bool(set(now) - set().union(*listed))

    superseded = {f.path for f in report.findings if f.code == "review-superseded"}
    records = {path for path in superseded if path.suffix == ".yaml"}
    assert records == {path for path in earlier if not current(path)}, report.render(built_example)
    rounds = {review / f"round-{number}" for number in range(1, latest) if missed(number)}
    assert rounds and superseded - records == rounds, superseded
    assert not failures(report), report.render(built_example)


# ---------------------------------------------------------------- the complete case


def test_the_example_passes_a_submission_check(project: Path) -> None:
    report = report_for(project, submission=True)
    assert report.ok, report.render(project)
    assert report.counts["review_rounds_complete"] == 2
    assert report.counts["review_open_major"] == 0


def test_every_review_applies_to_the_current_manuscript(project: Path) -> None:
    projekt, _ = load_project(project)
    digest = manuscript_digest(projekt)
    for path in (project / "review").rglob("*.yaml"):
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert document["manuscript_sha256"] == digest, path.name


# ---------------------------------------------------------------- no review at all


def test_an_unreviewed_manuscript_informs_but_does_not_block_a_draft(project: Path) -> None:
    shutil.rmtree(project / "review")
    report = report_for(project)
    assert "no-review" in codes(report)
    assert report.ok, "a draft build must not require a completed review"


def test_an_unreviewed_manuscript_blocks_a_submission(project: Path) -> None:
    shutil.rmtree(project / "review")
    assert "no-review" in failures(report_for(project, submission=True))


# ---------------------------------------------------------------- incomplete rounds


def test_a_reviewer_who_has_not_reported_is_named(project: Path) -> None:
    (project / BIOSTAT).unlink()
    report = report_for(project, submission=True)
    assert "review-missing" in failures(report)
    assert any("biostatistician" in f.message for f in report.failures)


def test_a_missing_reviewer_only_warns_on_a_draft(project: Path) -> None:
    (project / BIOSTAT).unlink()
    report = report_for(project)
    assert report.ok
    assert "review-missing" in codes(report)


def test_too_few_rounds_is_reported(project: Path) -> None:
    shutil.rmtree(project / "review" / "round-2")
    (project / PANEL_2).unlink()
    report = report_for(project, submission=True)
    assert "rounds-outstanding" in failures(report)


def test_the_required_number_of_rounds_is_configurable(project: Path) -> None:
    shutil.rmtree(project / "review" / "round-2")
    (project / PANEL_2).unlink()
    edit_yaml(project / "paper.yaml", lambda d: d.update(review={"rounds_required": 1}))
    assert report_for(project, submission=True).ok


# ---------------------------------------------------------------- staleness


def test_editing_the_manuscript_makes_the_reviews_stale(project: Path) -> None:
    """A review of the old Results is not a review of the new ones."""
    path = project / "manuscript" / "main.md"
    edited = path.read_text(encoding="utf-8") + "\n\nAn added paragraph.\n"
    path.write_text(edited, encoding="utf-8")
    report = report_for(project, submission=True)
    assert "review-stale" in failures(report)
    assert len([f for f in report.failures if f.code == "review-stale"]) == 5


# ---------------------------------------------------------------- open findings


def test_an_unanswered_major_finding_blocks_a_submission(project: Path) -> None:
    def mutate(document):
        document["findings"][0]["resolution"] = ""
        document["findings"][0].pop("overridden", None)

    edit_yaml(project / BIOSTAT, mutate)
    report = report_for(project, submission=True)
    assert "open-major-finding" in failures(report)
    assert report.counts["review_open_major"] == 1


def test_an_override_answers_a_major_finding(project: Path) -> None:
    """A recorded reason is a legitimate answer to a reviewer; silence is not."""

    def mutate(document):
        document["findings"][0]["resolution"] = ""
        document["findings"][0]["overridden"] = "The cell counts are large; no action needed."

    edit_yaml(project / BIOSTAT, mutate)
    assert report_for(project, submission=True).ok


def test_unanswered_minor_findings_do_not_block(project: Path) -> None:
    def mutate(document):
        for finding in document["findings"]:
            if finding["severity"] != "major":
                finding["resolution"] = ""
                finding.pop("overridden", None)

    edit_yaml(project / BIOSTAT, mutate)
    assert report_for(project, submission=True).ok


def test_an_open_finding_is_reported_with_its_text(project: Path) -> None:
    def mutate(document):
        document["findings"][0]["resolution"] = ""
        document["findings"][0].pop("overridden", None)

    edit_yaml(project / BIOSTAT, mutate)
    finding = next(f for f in report_for(project).findings if f.code == "open-major-finding")
    assert "biostatistician" in finding.message
    assert "contingency table" in finding.message


# ---------------------------------------------------------------- blinding


def test_an_unblinded_second_round_warns(project: Path) -> None:
    """A second panel that read the first inherits its blind spots."""
    edit_yaml(project / PANEL_2, lambda d: d.update(blinded=False))
    report = report_for(project)
    assert "round-not-blinded" in codes(report)


def test_the_first_round_is_not_expected_to_be_blinded(project: Path) -> None:
    assert not yaml.safe_load((project / PANEL_1).read_text(encoding="utf-8"))["blinded"]
    assert "round-not-blinded" not in codes(report_for(project))


# ---------------------------------------------------------------- panel mechanics


def test_opening_a_panel_records_the_manuscript_it_saw(project: Path) -> None:
    projekt, _ = load_project(project)
    path = open_panel(
        projekt,
        3,
        [{"id": "adversarial", "remit": "Find the reason to reject."}],
    )
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert document["manuscript_sha256"] == manuscript_digest(projekt)
    assert document["blinded"] is True, "rounds after the first default to blinded"
    assert (project / "review" / "round-3").is_dir()


def test_a_first_panel_defaults_to_unblinded(project: Path) -> None:
    shutil.rmtree(project / "review")
    projekt, _ = load_project(project)
    path = open_panel(projekt, 1, [{"id": "someone", "remit": "Everything."}])
    assert yaml.safe_load(path.read_text(encoding="utf-8"))["blinded"] is False


def test_panels_are_found_in_order(project: Path) -> None:
    projekt, _ = load_project(project)
    assert [number for number, _path in panels(projekt)] == [1, 2]


@pytest.mark.parametrize("field", ["remit", "id"])
def test_a_panel_missing_a_required_field_is_rejected(project: Path, field: str) -> None:
    edit_yaml(project / PANEL_1, lambda d: d["reviewers"][0].pop(field))
    assert "schema-violation" in failures(report_for(project))


def test_the_digest_changes_with_the_manuscript_and_not_otherwise(project: Path) -> None:
    projekt, _ = load_project(project)
    before = manuscript_digest(projekt)
    assert manuscript_digest(projekt) == before
    path = project / "manuscript" / "main.md"
    path.write_text(path.read_text(encoding="utf-8") + "x", encoding="utf-8")
    assert manuscript_digest(projekt) != before


# ------------------------------------------------ what a review says it read (file_sha256)


def scope_reviews(root: Path, files: dict[str, str] | None = None, *, only: str = "") -> None:
    """Give every review record in the project a `file_sha256` map."""
    from manuscript_guard.gates.review import file_digests

    digests = file_digests(load_project(root)[0]) if files is None else files
    for path in sorted((root / "review").rglob("*.yaml")):
        if only and path.stem != only:
            continue
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(document, dict) or document.get("schema", "").endswith("panel/1"):
            continue
        document["file_sha256"] = dict(digests)
        path.write_text(
            yaml.safe_dump(document, sort_keys=False, allow_unicode=True), encoding="utf-8"
        )


def split_manuscript(root: Path) -> tuple[Path, Path]:
    """Two files where the example has one, so scoping has something to scope."""
    main = root / "manuscript" / "main.md"
    discussion = root / "manuscript" / "zz-discussion.md"
    discussion.write_text(
        "# Discussion\n\nThe finding is, on the whole, consistent with the literature.\n",
        encoding="utf-8",
    )
    return main, discussion


def test_editing_one_file_does_not_void_a_review_of_another(project: Path) -> None:
    """`review-stale` is a hard failure at submission, and it fired on a comma.

    `manuscript_digest` hashes every byte of every manuscript file together, so a typo fixed
    in the Discussion invalidated both completed panel rounds — including the
    biostatistician's read of the Methods. Copy-editing is the last thing anyone does to a
    paper, which put the harshest check in the toolkit at the worst possible moment.
    """
    main, discussion = split_manuscript(project)
    scope_reviews(project)
    assert "review-stale" not in codes(report_for(project, submission=True))

    scope_reviews(project, only="biostatistician", files=_digests_of(project, main))
    discussion.write_text(discussion.read_text(encoding="utf-8").replace(",", ""), encoding="utf-8")

    report = report_for(project, submission=True)
    stale = [f for f in report.findings if f.code == "review-stale"]
    assert stale, "reviewers who read the Discussion are stale"
    assert all("zz-discussion.md" in f.message for f in stale), "and it says which file moved"
    assert not any("biostatistician" in f.message for f in stale), (
        "the reviewer who only read the Methods is untouched"
    )


def test_a_reviewer_is_stale_when_the_file_they_read_changes(project: Path) -> None:
    main, _discussion = split_manuscript(project)
    scope_reviews(project)
    main.write_text(main.read_text(encoding="utf-8") + "\n\nA later thought.\n", encoding="utf-8")
    report = report_for(project, submission=True)
    assert "review-stale" in failures(report)
    assert all("main.md" in f.message for f in report.failures if f.code == "review-stale")


def test_a_file_nobody_read_leaves_the_round_incomplete(project: Path) -> None:
    """The hole that scoping would open, closed in the same change.

    Judging a record on the files it lists is only defensible while every manuscript file is
    on somebody's list. Otherwise a round of reviewers who each read the Methods would
    report complete over a Discussion none of them saw.
    """
    main, _discussion = split_manuscript(project)
    scope_reviews(project, files=_digests_of(project, main))
    report = report_for(project, submission=True)
    assert "review-uncovered" in failures(report)
    assert any("zz-discussion.md" in f.message for f in report.failures)
    assert report.counts["review_rounds_complete"] == 0


def test_a_record_that_lists_nothing_still_means_the_whole_manuscript(project: Path) -> None:
    """An older record falls back to what its writer intended, not to being current."""
    path = project / "manuscript" / "main.md"
    path.write_text(path.read_text(encoding="utf-8") + "\n\nA later thought.\n", encoding="utf-8")
    assert "review-stale" in codes(report_for(project, submission=True))
    assert "review-uncovered" not in codes(report_for(project, submission=True))


def test_one_unscoped_record_covers_the_round(project: Path) -> None:
    """A reviewer who read everything answers the coverage question for everyone."""
    main, _discussion = split_manuscript(project)
    scope_reviews(project, files=_digests_of(project, main), only="biostatistician")
    assert "review-uncovered" not in codes(report_for(project, submission=True))


def _digests_of(root: Path, *files: Path) -> dict[str, str]:
    import hashlib

    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files}


def test_two_files_with_the_same_name_are_both_covered(project: Path) -> None:
    """`file_digests` keyed by filename, and `source_files` walks subdirectories.

    Two files sharing a name collapsed into one dict entry. The loser vanished not only
    from `file_sha256` but from the set `review-uncovered` subtracts from — so a whole
    file could be unreviewed while the round reported complete.
    """
    from manuscript_guard.gates.review import file_digests

    nested = project / "manuscript" / "parts"
    nested.mkdir()
    (nested / "main.md").write_text("# Extra\n\nA section nobody reviewed.\n", encoding="utf-8")

    keys = set(file_digests(load_project(project)[0]))
    # The supplement is in scope for review too: a finding list describes what the reviewer
    # read, and leaving the supplement out is what lets it change under a review that still
    # claims to cover the manuscript.
    assert keys == {"main.md", "parts/main.md", "supplementary/S1_code_lists.md",
                    "supplementary/S2_controls.md"}, keys  # fmt: skip

    scope_reviews(project, files={"main.md": file_digests(load_project(project)[0])["main.md"]})
    report = report_for(project, submission=True)
    assert "review-uncovered" in failures(report)
    assert any("parts/main.md" in f.message for f in report.failures)


def test_a_duplicated_reviewer_id_is_reported(project: Path) -> None:
    """One review file answers every slot sharing its id, so a duplicate let one record
    stand in for two reviewers — and a panel's composition is the point of recording it."""

    def mutate(document):
        document["reviewers"].append(dict(document["reviewers"][0], remit="Something else."))

    edit_yaml(project / PANEL_1, mutate)
    report = report_for(project, submission=True)
    assert "duplicate-reviewer" in failures(report)


def test_editing_the_bibliography_makes_the_built_document_stale(project: Path) -> None:
    """An offline build bakes citeproc's output into the .docx from references.bib.

    Leaving that file out of the digest meant editing a reference's authors changed what
    the document says while the stamp still matched — the same slip `document_digest` was
    written to close, for the one input it forgot.
    """
    from manuscript_guard.gates.review import document_digest

    projekt, _ = load_project(project)
    bib = project / "literature" / "references.bib"
    before = document_digest(projekt)
    bib.write_text(
        bib.read_text(encoding="utf-8") + "\n@misc{extra, title={X}}\n", encoding="utf-8"
    )
    assert document_digest(projekt) != before


ATTESTED_ENTRY = """\
  - key: {key}
    value: {value}
    source: "A report on paper"
    locator: "p. 1"
    statement: "Read in the library."
    attested_on: 2026-08-03
"""


def _attested(root: Path, *entries: str) -> str:
    """The digest of what decides the built document, `attested.yaml` holding `entries`."""
    from manuscript_guard.gates.review import document_digest

    (root / "literature" / "attested.yaml").write_text(
        "schema: manuscript-guard/attested/1\nentries:" + ("\n" + "".join(entries) or " []\n"),
        encoding="utf-8")  # fmt: skip
    return document_digest(load_project(root)[0])


def test_an_attested_value_is_in_the_digest_as_it_prints(project: Path) -> None:
    """Each value by its key and as the paper prints it, in whatever order the file has them:
    what says who read it, where and in what words prints nowhere."""
    one = ATTESTED_ENTRY.format(key="agency.exposed", value=41200)
    other = ATTESTED_ENTRY.format(key="agency.sites", value=12)
    before = _attested(project, one, other)
    for same in ((other, one), (one + '    attested_by: "Ada Example"\n', other),
                 (one + '    note: "p. 1, second column"\n    unit: "patients"\n', other),
                 (one.replace("on paper", "in print"), "# seen\n" + other),
                 (one + '    display: "41200"\n', other)):  # fmt: skip
        assert _attested(project, *same) == before, same
    for changed in ((one.replace("41200", "41201"), other), (one,), (other,),
                    (one + '    display: "41 200"\n', other),
                    (one.replace("exposed", "treated"), other),
                    (one.replace("41200", "12"), other.replace("12", "41200"))):  # fmt: skip
        assert _attested(project, *changed) != before, changed


def test_a_project_with_no_attested_value_keeps_the_digest_it_had(project: Path) -> None:
    """No document and no approval of such a project becomes stale by the file being read: not
    where it is not there, holds no entry, as `init` writes it, or cannot be read."""
    from manuscript_guard.gates.review import document_digest
    from manuscript_guard.scaffold import ATTESTED

    path = project / "literature" / "attested.yaml"
    with_one = document_digest(load_project(project)[0])
    path.unlink()
    without = document_digest(load_project(project)[0])
    assert with_one != without
    for text in (ATTESTED, "schema: manuscript-guard/attested/1\nentries: []\n", "",
                 "entries: 3\n", "- a list\n", "entries: [\n"):  # fmt: skip
        path.write_text(text, encoding="utf-8")
        assert document_digest(load_project(project)[0]) == without, text


def test_a_stamp_from_before_the_attested_values_were_held_to_holds_for_the_rest(
    project: Path,
) -> None:
    """Round 1 of #1389: the file a journal or a co-author has keeps the stamp it was sent
    with, and one made before says nothing of the attested values. It is of the manuscript as
    it stands as far as it can say, until anything else of it changes."""
    from manuscript_guard.gates.review import document_digest, stamp_holds

    loaded = load_project(project)[0]
    now, before = document_digest(loaded), document_digest(loaded, attested=False)
    assert now != before
    assert stamp_holds(loaded, now) and stamp_holds(loaded, before)
    assert not stamp_holds(loaded, None) and not stamp_holds(loaded, "0" * 64)
    path = project / "literature" / "attested.yaml"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace('display: "41 200"', 'display: "41,200"'), encoding="utf-8")
    assert document_digest(load_project(project)[0]) != now
    assert not stamp_holds(load_project(project)[0], now)
    assert stamp_holds(load_project(project)[0], before)
    path.write_text(text, encoding="utf-8")
    revise(project)
    assert not stamp_holds(load_project(project)[0], now)
    assert not stamp_holds(load_project(project)[0], before)


# ------------------------------------------------ after a revision: a later round supersedes


def revise(root: Path) -> None:
    path = root / "manuscript" / "main.md"
    path.write_text(path.read_text(encoding="utf-8") + "\n\nAdded in revision.\n", "utf-8")


def record_round(root: Path, number: int, *reviewers: str) -> None:
    from manuscript_guard.record import write_review

    for reviewer in reviewers:
        write_review(
            load_project(root)[0],
            reviewer,
            verdict="minor-revision",
            round_number=number,
            remit="the revised manuscript as it now stands",
        )
    edit_yaml(project_panel(root, number), lambda d: d.update(blinded=True))


def project_panel(root: Path, number: int) -> Path:
    return root / "review" / f"panel-{number}.yaml"


def test_a_complete_later_round_supersedes_the_stale_ones(project: Path) -> None:
    """Editing the manuscript made every earlier record stale, and recording a new round —
    what `review --record` tells the author to do instead of re-stamping one — cleared none
    of them. The only ways to pass were hand-editing a digest or deleting a round."""
    revise(project)
    record_round(project, 3, "fresh-reader")

    report = report_for(project, submission=True)
    assert report.ok, report.render(project)
    superseded = [f for f in report.findings if f.code == "review-superseded"]
    assert len(superseded) == 5, [f.message for f in report.findings]
    assert all(f.severity == INFO and "round 3" in f.message for f in superseded)
    assert report.counts["review_rounds_complete"] == 3


def test_a_superseding_round_must_itself_be_current(project: Path) -> None:
    revise(project)
    record_round(project, 3, "fresh-reader")
    revise(project)

    report = report_for(project, submission=True)
    stale = [f for f in report.failures if f.code == "review-stale"]
    assert len(stale) == 6, "rounds one, two and three all describe an earlier manuscript"
    assert "review-superseded" not in codes(report)


def test_an_incomplete_later_round_supersedes_nothing(project: Path) -> None:
    revise(project)
    record_round(project, 3, "fresh-reader")
    edit_yaml(
        project_panel(project, 3),
        lambda d: d["reviewers"].append({"id": "absent-reader", "remit": "the Discussion"}),
    )

    report = report_for(project, submission=True)
    assert "review-missing" in failures(report)
    assert len([f for f in report.failures if f.code == "review-stale"]) == 5


def test_a_superseded_rounds_unanswered_major_finding_still_blocks(project: Path) -> None:
    """History is not absolution: what a reviewer raised still needs an answer."""
    edit_yaml(
        project / BIOSTAT,
        lambda d: d["findings"].append(
            {"id": "b-99", "severity": "major", "where": "Methods", "finding": "No model."}
        ),
    )
    revise(project)
    record_round(project, 3, "fresh-reader")

    report = report_for(project, submission=True)
    assert "open-major-finding" in failures(report)
    assert "review-stale" not in failures(report)


def test_a_superseded_round_s_own_warnings_are_lowered_as_its_staleness_is(
    project: Path,
) -> None:
    """F15 of the Known-gaps triage: superseding lowered only `review-stale` and
    `review-uncovered`, so a warning of the earlier round's own, a file beside a record that
    the panel does not name, stayed a warning. It is information now, marked superseded,
    and so are `round-one-provider` and `figures-not-seen` (Basile, 2026-12-14)."""
    from manuscript_guard.gates.review import file_digests

    # Round 1's records read main.md alone, so a file added later is on nobody's list there.
    read = {"main.md": file_digests(load_project(project)[0])["main.md"]}
    for path in sorted((project / "review" / "round-1").glob("*.yaml")):
        edit_yaml(path, lambda d: d.update(file_sha256=read) if "verdict" in d else None)
    (project / "review" / "round-1" / "biostatistician.old.yaml").write_text(
        "a note\n", encoding="utf-8"
    )
    split_manuscript(project)
    revise(project)
    before = [f for f in report_for(project).findings if f.message.startswith("round 1:")]
    assert {"review-stale", "review-uncovered"} <= {f.code for f in before}
    record_round(project, 3, "fresh-reader")
    round_one = [f for f in report_for(project).findings if f.message.startswith("round 1:")]
    said = {(f.code, f.severity) for f in round_one}
    assert said == {("review-superseded", INFO), ("reading-unnamed", INFO)}
    lowered = [f.message for f in round_one if f.code == "review-superseded"]
    assert any("no reviewer read" in m and "zz-discussion.md" in m for m in lowered)
    assert any("no reviewer read" not in m for m in lowered)
    [unnamed] = [f for f in round_one if f.code == "reading-unnamed"]
    assert unnamed.message.endswith("[superseded by round 3]")


def test_a_record_nobody_filed_in_round_one_still_fails_after_a_complete_later_round(
    project: Path,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "An unfinished earlier round still blocks after a
    revision"): the round-one record never filed is `review-missing` though round three is
    complete and supersedes the rest; filing it, or taking the reviewer off that panel, is
    the way past."""
    (project / BIOSTAT).unlink()
    revise(project)
    record_round(project, 3, "fresh-reader")

    report = report_for(project, submission=True)
    [missing] = [f for f in report.failures if f.code == "review-missing"]
    assert missing.message.startswith("round 1:") and "biostatistician" in missing.message
    assert "review-superseded" in codes(report)
    assert failures(report) == {"review-missing"}

    edit_yaml(
        project / PANEL_1,
        lambda d: d.update(reviewers=[r for r in d["reviewers"] if r["id"] != "biostatistician"]),
    )
    assert report_for(project, submission=True).ok


def test_a_record_filed_late_for_round_one_lets_the_later_round_pass(project: Path) -> None:
    """The other way past "An unfinished earlier round still blocks after a revision": the
    round-one record filed, the submission passes."""
    from manuscript_guard.record import write_review

    (project / BIOSTAT).unlink()
    revise(project)
    record_round(project, 3, "fresh-reader")
    write_review(load_project(project)[0], "biostatistician", verdict="pass", round_number=1)
    report = report_for(project, submission=True)
    assert report.ok, report.render(project)


def test_a_file_added_in_revision_does_not_void_the_earlier_rounds(project: Path) -> None:
    """Scoped records cannot list a file written after them, so every earlier round was
    `review-uncovered` for ever, and `rounds_required` could not be met by one new round."""
    scope_reviews(project)
    split_manuscript(project)
    assert "review-uncovered" in failures(report_for(project, submission=True))

    record_round(project, 3, "fresh-reader")
    report = report_for(project, submission=True)
    assert report.ok, report.render(project)
    assert "review-superseded" in codes(report)


def test_following_the_refusal_to_restamp_leads_somewhere(project: Path, capsys) -> None:
    """End to end, through the commands: the advice `review --record` gives when it refuses
    to re-stamp a record has to be advice that works."""
    from manuscript_guard.cli import main

    revise(project)
    args = ["review", str(project), "--record", "biostatistician", "--verdict", "pass"]
    assert main(args) == 2
    assert "further round" in capsys.readouterr().err

    assert main([*args, "--round", "3"]) == 0
    assert main(["check", str(project), "--submission"]) == 0, capsys.readouterr().out


def test_the_stale_hint_is_a_command_that_runs(project: Path) -> None:
    """The hint left out --verdict, which the command requires, so following it exited 2."""
    revise(project)
    stale = next(f for f in report_for(project).findings if f.code == "review-stale")
    assert "--verdict" in stale.hint


# ---------------------------------------------------------------- sealing a record filed by hand
#
# `review --record` writes a record with no findings, and they are typed in afterwards, so a
# hand-filed reading is sealed with `review --seal` once they are. After that, what the reader
# wrote cannot change without `reading-altered`, and the answers still can.

THE_MAJOR = "- id: h1\n  severity: major\n  where: Methods\n  finding: No case definition.\n"


def file_by_hand(root: Path, reviewer: str = "fresh-reader", *flags: str) -> Path:
    from manuscript_guard.cli import main

    assert main(["review", str(root), "--record", reviewer, "--round", "3",
                 "--remit", "the manuscript as it stands",
                 "--verdict", "major-revision", *flags]) == 0  # fmt: skip
    rounds = root / "review" / ("design" if "--design" in flags else "")
    path = next((rounds / "round-3").glob(f"{reviewer}*.yaml"))
    text = path.read_text(encoding="utf-8")
    path.write_bytes(text.replace("findings: []\n", "findings:\n" + THE_MAJOR).encode("utf-8"))
    return path


def seal(root: Path, reviewer: str = "fresh-reader", *flags: str) -> int:
    from manuscript_guard.cli import main

    return main(["review", str(root), "--seal", reviewer, "--round", "3", *flags])


def test_recording_a_reading_says_how_to_seal_it(project: Path, capsys) -> None:
    file_by_hand(project)
    assert "review --seal fresh-reader --round 3" in capsys.readouterr().out


def test_an_unsealed_reading_with_a_major_finding_is_said_and_never_failed(
    project: Path,
) -> None:
    path = file_by_hand(project)
    report = report_for(project, submission=True)
    assert [f.path for f in report.warnings if f.code == "reading-unsealed"] == [path]
    assert "reading-unsealed" not in failures(report)


def test_an_unsealed_reading_with_no_major_finding_is_not_said(project: Path) -> None:
    path = file_by_hand(project)
    path.write_text(path.read_text(encoding="utf-8").replace("major", "minor"), "utf-8")
    assert "reading-unsealed" not in codes(report_for(project, submission=True))


def test_a_sealed_reading_keeps_every_byte_and_gains_one_line(project: Path) -> None:
    path = file_by_hand(project)
    before = path.read_bytes()
    assert seal(project) == 0
    after = path.read_bytes()
    assert after.startswith(before)
    assert re.fullmatch(rb"reading_sha256: [0-9a-f]{64}\n", after[len(before) :])
    assert "reading-unsealed" not in codes(report_for(project, submission=True))


def test_a_sealed_reading_softened_fails_and_answered_does_not(project: Path) -> None:
    path = file_by_hand(project)
    assert seal(project) == 0
    text = path.read_text(encoding="utf-8")

    path.write_text(text.replace("  finding: No case definition.\n",
                                 "  finding: No case definition.\n"
                                 "  resolution: Defined in Methods.\n"), "utf-8")  # fmt: skip
    assert not {"reading-altered", "open-major-finding"} & codes(report_for(project))

    path.write_text(text.replace("severity: major", "severity: minor"), "utf-8")
    assert "reading-altered" in failures(report_for(project, submission=True))


def test_a_reading_is_sealed_once(project: Path, capsys) -> None:
    path = file_by_hand(project)
    assert seal(project) == 0
    sealed = path.read_bytes()
    assert seal(project) == 2
    assert "sealed already" in capsys.readouterr().err
    assert path.read_bytes() == sealed


def test_a_named_reading_is_sealed_by_its_reader(project: Path) -> None:
    path = file_by_hand(project, "fresh-reader", "--reading", MODEL_A)
    assert path.name == "fresh-reader.openai-model-a.yaml"
    assert seal(project, "fresh-reader") == 2, "the plain record is not there"
    assert seal(project, "fresh-reader", "--reading", MODEL_A) == 0
    assert "reading_sha256" in yaml.safe_load(path.read_text(encoding="utf-8"))


def test_a_reading_with_windows_line_endings_is_sealed_in_them(project: Path) -> None:
    path = file_by_hand(project)
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    assert seal(project) == 0
    assert path.read_bytes().endswith(b"\r\n") and b"\r\n\r\n" not in path.read_bytes()
    assert "reading-altered" not in codes(report_for(project))


def test_a_reading_that_cannot_take_a_line_at_its_end_is_not_sealed(project: Path) -> None:
    """In flow style the file is one mapping in braces, and a line after it is not a key."""
    path = file_by_hand(project)
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    path.write_text(yaml.safe_dump(document, default_flow_style=True), "utf-8")
    before = path.read_bytes()
    assert seal(project) == 2
    assert path.read_bytes() == before


def test_a_reading_that_is_no_yaml_is_said_by_its_place_and_not_sealed(
    project: Path, capsys
) -> None:
    """In one line, as the command says everything else: the parser's own message ran over four,
    with the reader's sentence, a caret under it and `<unicode string>` for the file."""
    path = file_by_hand(project)
    path.write_text(path.read_text(encoding="utf-8").replace(
        "No case definition.", "No case definition: say which."), "utf-8")  # fmt: skip
    before = path.read_bytes()
    line = 1 + before[: before.index(b"No case definition")].count(b"\n")
    capsys.readouterr()
    assert seal(project) == 2
    out, err = capsys.readouterr()
    assert out == "" and path.read_bytes() == before
    assert err.count("\n") == 1 and "No case definition" not in err
    assert f"fresh-reader.yaml cannot be read as YAML: line {line}, column " in err
    assert "is not sealed" in err and "goes in quotes" in err


#: A key given twice, in the places of a record that have keys, and how it is typed.
TWICE = {
    "the-record": ("findings:\n", "verdict: pass\nfindings:\n", "verdict"),
    "a-finding": ("  finding: No case definition.\n",
                  "  finding: No case definition.\n  finding: No denominator.\n", "finding"),
    "a-finding-in-quotes": ("  finding: No case definition.\n",
                            "  finding: No case definition.\n  'finding': No denominator.\n",
                            "finding"),
    "a-finding-in-braces": ("findings:\n",
                            "findings:\n- {id: f0, severity: minor, finding: a, finding: b}\n",
                            "finding"),
}  # fmt: skip


@pytest.mark.parametrize("where", TWICE)
@pytest.mark.parametrize("design", [False, True], ids=["paper", "plan"])
def test_a_reading_with_one_key_twice_is_not_sealed(
    project: Path, capsys, where: str, design: bool
) -> None:
    """YAML keeps the last, so the reader's first words were lost to the seal and to the check,
    and nothing said so (#1367)."""
    path = file_by_hand(project, "fresh-reader", *(["--design"] if design else []))
    old, new, key = TWICE[where]
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1
    path.write_text(text.replace(old, new), encoding="utf-8", newline="\n")
    before = path.read_bytes()
    capsys.readouterr()
    assert seal(project, "fresh-reader", *(["--design"] if design else [])) == 2
    out, err = capsys.readouterr()
    assert out == "" and path.read_bytes() == before
    assert f"`{key}` is written twice" in err and "is not sealed" in err
    path.write_text(text, encoding="utf-8", newline="\n")
    assert seal(project, "fresh-reader", *(["--design"] if design else [])) == 0


def test_a_value_taken_from_another_finding_is_no_key_written_twice(project: Path) -> None:
    """A merge key gives what the finding itself then says otherwise."""
    path = file_by_hand(project)
    path.write_text(path.read_text(encoding="utf-8").replace("- id: h1\n", "- &first\n  id: h1\n")
                    + "- <<: *first\n  id: h2\n  finding: No denominator.\n", "utf-8")  # fmt: skip
    assert seal(project) == 0


#: Every flag `review --seal` does not take, with what it is given: it takes `--round`,
#: `--reading` and `--design`, and nothing else.
NOT_SEALING = [
    ["--record", "x", "--verdict", "pass"],
    ["--record-figure", "figures/forest.png", "--verdict", "pass"],
    ["--providers"],
    ["--run"],
    ["--dry-run"],
    ["--digest"],
    ["--verdict", "pass"],
    ["--summary", "All fine."],
    ["--by", "Somebody Else"],
    ["--remit", "another remit"],
    ["--files"],
    ["--submission"],
    ["--json"],
    ["--agreed", "0" * 64],
    ["--one-each"],
    ["--yes"],
    ["--ai-use"],
    ["--suggestions"],
]


@pytest.mark.parametrize("flag", NOT_SEALING)
def test_sealing_refuses_every_flag_it_does_not_take_and_seals_nothing(
    project: Path, flag: list[str], capsys
) -> None:
    """F15 of the Known-gaps triage: `--seal` refused five flags, answered `--digest` first
    and sealed nothing, and passed over eight others in silence, sealing as though they had
    not been given (`--verdict pass` looked as though it set the verdict it sealed). Each is
    refused in words now, and the reading is left as it was."""
    path = file_by_hand(project)
    capsys.readouterr()
    before = path.read_bytes()
    assert seal(project, "fresh-reader", *flag) == 2
    captured = capsys.readouterr()
    assert "--seal seals a reading already filed, on its own" in captured.err
    assert captured.out == ""
    assert path.read_bytes() == before
    # The other side: the flags it takes seal the reading.
    assert seal(project, "fresh-reader") == 0
    assert re.fullmatch(rb"reading_sha256: [0-9a-f]{64}\n", path.read_bytes()[len(before):])


@pytest.mark.parametrize("flag", [["--verdict", "pass"], ["--digest"], ["--yes"]])
def test_sealing_a_design_reading_refuses_the_flags_it_does_not_take(
    project: Path, flag: list[str], capsys
) -> None:
    """The same refusal for a design round's reading, whose seal goes through `--design`."""
    from manuscript_guard.cli import main

    assert main(["review", str(project), "--design", "--record", "methodologist", "--verdict",
                 "pass", "--remit", "Whether the comparators are valid"]) == 0  # fmt: skip
    record = project / "review" / "design" / "round-1" / "methodologist.yaml"
    before = record.read_bytes()
    capsys.readouterr()
    assert main(["review", str(project), "--design", "--seal", "methodologist", *flag]) == 2
    assert "--seal seals a reading already filed, on its own" in capsys.readouterr().err
    assert record.read_bytes() == before
    assert main(["review", str(project), "--design", "--seal", "methodologist"]) == 0
    assert record.read_bytes() != before


@pytest.mark.parametrize(("reader", "typed"), [
    ('Dr "Bob" Smith', "dr-bob-smith"), ("Dr $HOME", "dr-home"),
    ("Dr `whoami`", "dr-whoami"), ("Dr Smith\\", "dr-smith"), ("O'Brien $x", "o-brien-x"),
    # Round 1 of #1082: argparse may take a word that opens with a hyphen for an option, and
    # `--reading -bob` stopped with "expected one argument". Every such name is printed as
    # filed, `-Dr Tanaka` too, though argparse takes that one as a value.
    ("-bob", "bob"), ("-Dr Tanaka", "dr-tanaka"),
    # The other side: a name nothing acts in keeps the double quotes every shell takes,
    # and one of plain letters is bare.
    ("Dr Tanaka", '"Dr Tanaka"'), ("O'Brien", '"O\'Brien"'), ("Tanaka", "Tanaka"),
    # Round 1 of #1040: PowerShell splats a bare `@bob` and passes no value.
    ("@bob", '"@bob"'),
])  # fmt: skip
def test_the_seal_command_printed_names_the_reader_as_every_shell_reads_it(
    project: Path, reader: str, typed: str, capsys
) -> None:
    """F15 of the Known-gaps triage: the name went between double quotes as typed, so a
    `"`, a `$`, a backtick or a closing backslash was left for the shell to act on. It went
    between single quotes then, or as bash quotes it, and cmd takes no single quotes, nor
    PowerShell bash's quoting of an apostrophe (DESIGN.md, Known gaps, closed: "The command
    printed for sealing quotes a reader's name for bash"). A name that no quoting brings to
    all three shells alike is printed as its reading is filed, a bare word in each, and
    the command as printed seals the reading."""
    import shlex

    from manuscript_guard.cli import main

    path = file_by_hand(project, "fresh-reader", f"--reading={reader}")
    out = capsys.readouterr().out
    command = f"manuscript-guard review --seal fresh-reader --round 3 --reading {typed}"
    assert f"`{command}`" in out
    assert shlex.split(command)[-1] in (reader, path.stem.split(".", 1)[1])
    argv = shlex.split(command)[1:]
    assert main([argv[0], str(project), *argv[1:]]) == 0
    assert re.search(r"(?m)^reading_sha256: [0-9a-f]{64}$", path.read_text(encoding="utf-8"))
    assert yaml.safe_load(path.read_text(encoding="utf-8"))["reader"] == reader


def test_a_word_of_a_printed_command_is_one_every_shell_reads_alike_or_none() -> None:
    """`shell_words.word`: bare, then double quotes, and otherwise None, for the caller to
    print a word that needs no quoting (DESIGN.md, Known gaps, closed: "The command printed
    for sealing quotes a reader's name for bash"). Single quotes, which cmd passes on as
    part of the word, and bash's quoting of an apostrophe, which PowerShell does not read,
    are never printed."""
    import shlex

    from manuscript_guard.shell_words import word

    assert word("a-b_c.1") == "a-b_c.1"
    # Round 1 of #1040: cmd passes single quotes on as part of the word, so a `%`, which
    # only cmd acts on, and a closing `!`, which bash leaves, keep the double quotes.
    assert word("50%") == '"50%"'
    assert word("Hey!") == '"Hey!"'
    assert word("@bob") == '"@bob"' and word("a@b") == "a@b"
    # The other side: a `!` anywhere else, or two of them, is bash's to expand; two `%`
    # are cmd's to fill in; a curved double quote ends PowerShell's string; a line break
    # ends cmd's command; and `"`, `$`, a backtick and a backslash act for bash.
    for name in ("a!b", "Hey!!", "a%PATH%b", "Dr \N{LEFT DOUBLE QUOTATION MARK}Bob",
                 "Dr Bob\N{DOUBLE LOW-9 QUOTATION MARK}", "a\nb", 'Dr "Bob"', "a$b", "a`b",
                 "a\\", "O'Brien $x"):  # fmt: skip
        assert word(name) is None, name
    curved = "Dr \N{LEFT SINGLE QUOTATION MARK}Bob\N{RIGHT SINGLE QUOTATION MARK}"
    for name in ("Tanaka", "Dr Tanaka", "O'Brien", "50%", "@bob", "Hey!", curved):
        assert shlex.split(word(name)) == [name], name


def test_a_printed_reader_that_no_shell_reads_alike_is_named_as_filed() -> None:
    """`gates.review.reading_word`: the name as `shell_words.word` prints it where it can,
    else the name its reading is filed under, which is a bare word to every shell; and a name
    that names no reading, which no command prints, as bash quotes it."""
    from manuscript_guard.gates.review import reading_slug, reading_word
    from manuscript_guard.shell_words import _BARE

    assert reading_word("Dr Tanaka") == '"Dr Tanaka"'
    for name in ('Dr "Bob" Smith', "a%PATH%b", "O'Brien $x", "Hey!!", "-bob", "--Tanaka"):
        assert reading_word(name) == reading_slug(name), name
        assert _BARE.fullmatch(reading_word(name)), name
    assert reading_word("$$$") == "'$$$'"


# ---------------------------------------------------------------- several readings of a remit
#
# One reviewer's remit can be read more than once: by several models, by a model and a
# person. Each reading is a record of its own, `<reviewer>.<reader>.yaml`, beside the plain
# `<reviewer>.yaml`. A panel may name the readers it expects of a reviewer, and then each of
# them has to file. A panel that names none is read exactly as before.

MODEL_A = "openai/model-a"
MODEL_B = "mistral/model-b"
DESK = Path("review") / "round-2" / "desk-editor.yaml"
DESK_A = Path("review") / "round-2" / "desk-editor.openai-model-a.yaml"
DESK_B = Path("review") / "round-2" / "desk-editor.mistral-model-b.yaml"


def add_reading(
    root: Path, reviewer: str, reader: str, *, number: int = 2, verdict: str = "minor-revision"
) -> Path:
    from manuscript_guard.record import write_review

    project, _ = load_project(root)
    return write_review(
        project, reviewer, verdict=verdict, round_number=number, reading=reader
    ).path


def expect_readers(root: Path, number: int, reviewer: str, *readers: str) -> None:
    def mutate(document):
        entry = next(r for r in document["reviewers"] if r["id"] == reviewer)
        entry["readers"] = list(readers)

    edit_yaml(project_panel(root, number), mutate)


def test_a_reading_by_a_model_counts_beside_a_record_filed_by_hand(project: Path) -> None:
    path = add_reading(project, "desk-editor", MODEL_A)
    assert path == project / DESK_A
    report = report_for(project, submission=True)
    assert report.ok, report.render(project)
    assert report.counts["review_rounds_complete"] == 2
    assert report.counts["review_readings"] == 6


def test_a_remit_needs_one_reading_and_any_kind_will_do(project: Path) -> None:
    """A panel that names no readers is read as it always was, whoever filed."""
    (project / DESK).unlink()
    assert "review-missing" in failures(report_for(project, submission=True))
    add_reading(project, "desk-editor", MODEL_A)
    report = report_for(project, submission=True)
    assert report.ok, report.render(project)


def test_a_reader_the_panel_names_must_report(project: Path) -> None:
    """One provider failing must not leave a round that looks complete."""
    expect_readers(project, 2, "desk-editor", MODEL_A, MODEL_B)
    add_reading(project, "desk-editor", MODEL_A)

    report = report_for(project, submission=True)
    missing = [f for f in report.failures if f.code == "reading-missing"]
    assert len(missing) == 1
    assert "desk-editor" in missing[0].message and MODEL_B in missing[0].message
    assert missing[0].path == project / DESK_B
    assert "rounds-outstanding" in failures(report)
    assert report.counts["review_rounds_complete"] == 1


def test_a_missing_reading_only_warns_on_a_draft(project: Path) -> None:
    expect_readers(project, 2, "desk-editor", MODEL_A)
    report = report_for(project)
    assert report.ok
    assert "reading-missing" in codes(report)


def test_every_named_reader_reporting_completes_the_round(project: Path) -> None:
    expect_readers(project, 2, "desk-editor", MODEL_A, MODEL_B)
    add_reading(project, "desk-editor", MODEL_A)
    add_reading(project, "desk-editor", MODEL_B)
    report = report_for(project, submission=True)
    assert report.ok, report.render(project)
    assert report.counts["review_rounds_complete"] == 2


def test_a_record_filed_by_hand_does_not_stand_in_for_a_named_reader(project: Path) -> None:
    expect_readers(project, 2, "desk-editor", MODEL_A)
    assert (project / DESK).exists()
    report = report_for(project, submission=True)
    assert "reading-missing" in failures(report)
    assert "review-missing" not in codes(report), "the remit was read, only not by that reader"


def test_a_person_can_be_a_named_reader(project: Path) -> None:
    """Mixed panels: a co-author's reading is asked for beside the models'."""
    expect_readers(project, 2, "desk-editor", MODEL_A, "Dr Tanaka")
    add_reading(project, "desk-editor", MODEL_A)
    assert "reading-missing" in failures(report_for(project, submission=True))
    path = add_reading(project, "desk-editor", "Dr Tanaka")
    assert path.name == "desk-editor.dr-tanaka.yaml"
    assert report_for(project, submission=True).ok


def test_a_major_finding_from_any_reader_must_be_answered(project: Path) -> None:
    """Another reader's clean reading of the same remit does not answer it."""
    path = add_reading(project, "desk-editor", MODEL_A, verdict="major-revision")
    edit_yaml(
        path,
        lambda d: d["findings"].append(
            {"id": "f1", "severity": "major", "finding": "The abstract claims a risk."}
        ),
    )
    report = report_for(project, submission=True)
    blocking = [f for f in report.failures if f.code == "open-major-finding"]
    assert len(blocking) == 1
    assert "desk-editor" in blocking[0].message and MODEL_A in blocking[0].message
    assert "The abstract claims a risk." in blocking[0].message

    edit_yaml(path, lambda d: d["findings"][0].update(overridden="It says reporting, not risk."))
    assert report_for(project, submission=True).ok


def test_an_open_finding_from_a_record_filed_by_hand_reads_as_before(project: Path) -> None:
    def mutate(document):
        document["findings"][0]["resolution"] = ""
        document["findings"][0].pop("overridden", None)

    edit_yaml(project / BIOSTAT, mutate)
    finding = next(f for f in report_for(project).findings if f.code == "open-major-finding")
    assert finding.message.startswith("biostatistician ")
    assert "[" not in finding.message.split(":")[0]


def test_a_reading_goes_stale_like_any_record(project: Path) -> None:
    add_reading(project, "desk-editor", MODEL_A)
    revise(project)
    stale = [f for f in report_for(project, submission=True).failures if f.code == "review-stale"]
    assert len(stale) == 6
    assert any(MODEL_A in f.message for f in stale)


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d.update(reader=MODEL_B),
        lambda d: d.update(reviewer="clinical-reader"),
        lambda d: d.update(round=1),
        lambda d: d.pop("reader"),
    ],
    ids=["another reader's name", "another reviewer", "another round", "no reader"],
)
def test_a_reading_that_is_not_what_its_file_name_says_is_refused(project: Path, change) -> None:
    """The file name is how a reader is asked for and found. A record under one name that
    says another inside it is one reader's work standing in for another's."""
    edit_yaml(add_reading(project, "desk-editor", MODEL_A), change)
    report = report_for(project, submission=True)
    misfiled = [f for f in report.failures if f.code == "reading-misfiled"]
    assert len(misfiled) == 1 and DESK_A.name in misfiled[0].message
    assert "reading-missing" not in codes(report), "one finding for one fault"
    assert report.counts["review_rounds_complete"] == 1
    assert report.counts["review_readings"] == 5


def test_a_copy_of_one_readers_record_does_not_answer_for_another(project: Path) -> None:
    expect_readers(project, 2, "desk-editor", MODEL_A, MODEL_B)
    shutil.copy(add_reading(project, "desk-editor", MODEL_A), project / DESK_B)
    report = report_for(project, submission=True)
    misfiled = [f for f in report.failures if f.code == "reading-misfiled"]
    assert len(misfiled) == 1 and DESK_B.name in misfiled[0].message
    assert MODEL_A in misfiled[0].message, "it says whose reading the file really is"
    assert report.counts["review_rounds_complete"] == 1


def test_the_reviewers_plain_record_does_not_answer_for_a_named_reader(project: Path) -> None:
    """Whatever it says inside. A named reader's reading is the file named for that reader,
    and nothing else: another remit's reading copied over `desk-editor.yaml`, or the plain
    record given a `reader:` line, satisfied the panel when records answered by content."""
    expect_readers(project, 2, "desk-editor", MODEL_A)
    edit_yaml(project / DESK, lambda d: d.update(reader=MODEL_A))
    report = report_for(project, submission=True)
    missing = [f for f in report.failures if f.code == "reading-missing"]
    assert len(missing) == 1 and missing[0].path == project / DESK_A
    assert report.counts["review_readings"] == 5, "the plain record still counts as itself"


def test_two_files_under_one_readers_name_are_reported(project: Path) -> None:
    """Possible where the file system tells the two names apart: by case, or by how an
    accented letter is stored."""
    first = add_reading(project, "desk-editor", MODEL_A)
    second = first.with_name("desk-editor.OpenAI-Model-A.yaml")
    if second.exists():
        pytest.skip("this file system does not tell names apart by case")
    shutil.copy(first, second)
    report = report_for(project, submission=True)
    duplicate = [f for f in report.failures if f.code == "duplicate-reading"]
    assert len(duplicate) == 1 and MODEL_A in duplicate[0].message
    assert report.counts["review_rounds_complete"] == 1


def test_two_files_under_one_name_stored_two_ways_are_reported(project: Path) -> None:
    """An accented letter is one character, or a letter and a mark after it. NTFS and most
    Linux file systems keep the two spellings as two files; the reader is one."""
    reader = "Zo" + chr(0xE9)
    first = add_reading(project, "desk-editor", reader)
    second = first.with_name(unicodedata.normalize("NFD", first.name))
    assert second.name != first.name
    if second.exists():
        pytest.skip("this file system does not tell the two spellings apart")
    shutil.copy(first, second)
    report = report_for(project, submission=True)
    duplicate = [f for f in report.failures if f.code == "duplicate-reading"]
    assert len(duplicate) == 1 and reader in duplicate[0].message
    assert report.counts["review_rounds_complete"] == 1


def test_a_record_that_does_not_fit_its_schema_is_not_also_said_to_be_missing(
    project: Path,
) -> None:
    """It is there, and wrong: one finding for one fault, as before readings had names."""
    edit_yaml(project / BIOSTAT, lambda d: d.pop("verdict"))
    report = report_for(project, submission=True)
    assert "schema-violation" in failures(report)
    assert "review-missing" not in codes(report)
    assert report.counts["review_rounds_complete"] == 1


def test_a_malformed_reading_leaves_the_round_unfinished(project: Path) -> None:
    expect_readers(project, 2, "desk-editor", MODEL_A)
    (project / DESK_A).write_text(
        f"schema: manuscript-guard/review/1\nround: 2\nreader: {MODEL_A}\n", "utf-8"
    )
    report = report_for(project, submission=True)
    assert "schema-violation" in failures(report)
    assert "reading-missing" not in codes(report)
    assert report.counts["review_rounds_complete"] == 1


def test_a_copy_kept_beside_a_record_does_not_start_failing_a_submission(project: Path) -> None:
    """Before readings had names, `biostatistician.old.yaml` was nothing to the gate."""
    shutil.copy(project / BIOSTAT, project / "review" / "round-1" / "biostatistician.old.yaml")
    (project / "review" / "round-1" / "biostatistician.notes.yaml").write_text("- a note\n")
    report = report_for(project, submission=True)
    assert report.ok, report.render(project)
    assert report.counts["review_readings"] == 5
    unnamed = [f for f in report.findings if f.code == "reading-unnamed"]
    assert sorted(f.path.name for f in unnamed) == [
        "biostatistician.notes.yaml",
        "biostatistician.old.yaml",
    ]
    assert all(f.severity == "warn" for f in unnamed)
    assert "`readers`" in unnamed[0].hint and "by hand" in unnamed[0].hint
    assert "--reading" not in unnamed[0].hint, (
        "`review --record --reading` stops at a file that is already there, so it is not a "
        "way out of this warning"
    )


def test_a_reading_nobody_named_in_the_panel_is_not_read_and_says_how_to_be(
    project: Path,
) -> None:
    """The panel says who reads. A file put beside a record by hand, with a major finding
    in it, is not a reading until the panel names its reader, and the warning says so. The
    cost of not guessing: this one finding is not counted until somebody acts on the
    warning."""
    path = add_reading(project, "desk-editor", MODEL_A, verdict="major-revision")
    edit_yaml(
        path, lambda d: d["findings"].append({"id": "f1", "severity": "major", "finding": "X."})
    )
    assert "open-major-finding" in failures(report_for(project, submission=True))

    edit_yaml(project_panel(project, 2), lambda d: d["reviewers"][0].pop("readers"))
    report = report_for(project, submission=True)
    assert report.ok, report.render(project)
    assert report.counts["review_readings"] == 5
    [unnamed] = [f for f in report.findings if f.code == "reading-unnamed"]
    assert path.name in unnamed.message and "desk-editor's `readers`" in unnamed.hint

    expect_readers(project, 2, "desk-editor", MODEL_A)
    assert "open-major-finding" in failures(report_for(project, submission=True))


@pytest.mark.parametrize(
    "content",
    [
        b"\xff\xfe" + "reader: x\n".encode("utf-16-le"),
        b"a: &a [*a]\n",
        b"[" * 3000,
        b"reader: somebody\nsummary: a note that parses and has a reader line\n",
        b"reader: Fixed: not YAML\n",
        b"\x00\x01\x02",
    ],
    ids=["utf-16", "a YAML loop", "deep nesting", "a note with a reader", "not YAML", "bytes"],
)
def test_a_file_the_panel_does_not_name_is_never_opened(project: Path, content: bytes) -> None:
    """Whatever is in it. Opened, a file like these raised, or failed its schema on a
    draft, or was guessed to be a reading from a line it happened to hold."""
    (project / "review" / "round-2" / "desk-editor.notes.yaml").write_bytes(content)
    for submission in (False, True):
        report = report_for(project, submission=submission)
        assert report.ok, report.render(project)
        assert [f.code for f in report.findings] == ["reading-unnamed"]


@pytest.mark.parametrize(
    "spoil",
    [
        lambda text: text.encode("utf-16"),
        lambda text: text.replace("findings:", "summary: Fixed: it says so.\nfindings:").encode(),
        lambda text: text.replace("\n", "\r").replace("verdict:", "verdict: a: b\rx:").encode(),
        lambda text: ("  " + text.replace("\n", "\n  ")).replace("verdict:", "x: y: z\n  v:")
        .encode(),
        lambda text: b"\xef\xbb\xbf" + text.replace("reader:", '"reader": [').encode(),
        lambda text: b"{" + text.encode()[:200],
    ],
    ids=["utf-16", "a colon in a value", "CR line ends", "indented", "a quoted key", "JSON cut"],
)
def test_a_reading_the_panel_asks_for_that_cannot_be_read_fails(project: Path, spoil) -> None:
    """With unanswered major findings in it. Decided from the file's contents, each of these
    was taken for a note in one review round or another, and the submission passed."""
    path = add_reading(project, "desk-editor", MODEL_A, verdict="major-revision")
    edit_yaml(
        path,
        lambda d: d["findings"].extend(
            [
                {"id": "f1", "severity": "major", "finding": "The abstract claims a risk."},
                {"id": "f2", "severity": "major", "finding": "No denominator is given."},
            ]
        ),
    )
    assert report_for(project, submission=True).counts["review_open_major"] == 2

    path.write_bytes(spoil(path.read_text(encoding="utf-8")))
    report = report_for(project, submission=True)
    assert not report.ok
    assert "reading-unreadable" in failures(report) or "schema-violation" in failures(report)
    assert report.counts["review_rounds_complete"] == 1
    assert not report_for(project).ok, "on a draft too: what it held cannot be counted"


def test_a_file_that_only_looks_like_a_reading_of_another_reviewer_is_not_one(
    project: Path,
) -> None:
    """`desk-editor.x.yaml` is a reading for `desk-editor`, and never for `desk`."""
    edit_yaml(
        project_panel(project, 2),
        lambda d: d["reviewers"].append({"id": "desk", "remit": "the desk"}),
    )
    add_reading(project, "desk-editor", MODEL_A)
    report = report_for(project, submission=True)
    assert [f.message for f in report.failures if f.code == "review-missing"] == [
        "round 2: desk has not reported"
    ]


def test_the_strictest_verdict_is_reported_and_decides_nothing(project: Path) -> None:
    """G11 has never gated on a verdict: a record cannot be re-stamped, so a verdict could
    only be cleared by a further round. What blocks is an unanswered major finding."""
    from manuscript_guard.gates.review import round_summaries

    add_reading(project, "desk-editor", MODEL_A, verdict="reject")
    projekt, _ = load_project(project)
    first, second = round_summaries(projekt)
    assert (first.number, second.number) == (1, 2)
    assert second.strictest.verdict == "reject"
    assert (second.strictest.reviewer, second.strictest.reader) == ("desk-editor", MODEL_A)
    assert [(r.reviewer, r.reader) for r in second.readings] == [
        ("desk-editor", None),
        ("desk-editor", MODEL_A),
        ("clinical-reader", None),
    ]
    assert report_for(project, submission=True).ok


def test_the_status_names_each_reading_and_the_strictest_verdict(project: Path, capsys) -> None:
    from manuscript_guard.cli import main

    add_reading(project, "desk-editor", MODEL_A, verdict="reject")
    assert main(["review", str(project), "--submission"]) == 0
    out = capsys.readouterr().out
    assert "round 2: panel-2.yaml" in out
    assert "strictest verdict: reject (desk-editor, openai/model-a)" in out
    line = next(line for line in out.splitlines() if MODEL_A in line and "desk-editor" in line)
    assert "reject" in line


@pytest.mark.parametrize(
    "reader, slug",
    [
        ("openai/model-a", "openai-model-a"),
        ("openrouter/vendor/Model.4.1:free", "openrouter-vendor-model-4-1-free"),
        ("Dr Tanaka", "dr-tanaka"),
        ("--x--", "x"),
        ("///", ""),
        ("Ren\N{LATIN SMALL LETTER E WITH ACUTE}e", "ren\N{LATIN SMALL LETTER E WITH ACUTE}e"),
        ("Rene\N{COMBINING ACUTE ACCENT}e", "ren\N{LATIN SMALL LETTER E WITH ACUTE}e"),
        (
            "\N{DEVANAGARI LETTER RA}\N{DEVANAGARI VOWEL SIGN II}",
            "\N{DEVANAGARI LETTER RA}\N{DEVANAGARI VOWEL SIGN II}",
        ),
    ],
)
def test_a_readers_name_as_part_of_a_file_name(reader: str, slug: str) -> None:
    from manuscript_guard.gates.review import reading_slug

    assert reading_slug(reader) == slug


def test_a_record_may_say_who_read_and_how_the_reading_was_made(project: Path) -> None:
    from manuscript_guard.contracts._schema import read_structured, validate

    path = project / DESK
    document = read_structured(path)
    document["reader"] = MODEL_A
    document["rejection_tests"] = [
        {"test": "The abstract claims more than the paper.", "holds": False, "evidence": "None."}
    ]
    document["provenance"] = {
        "provider": "openai",
        "model": "model-a",
        "model_reported": "model-a-2026-09-01",
        "host": "api.openai.com",
        "prompt_sha256": "0" * 64,
        "response_id": "chatcmpl-123",
        "finish": "stop",
        "input_tokens": 4000,
        "output_tokens": 900,
        "tool_version": "0.2.340",
    }
    assert validate(document, "review", path).ok

    for extra in ({"api_key": "x"}, {"authorization": "Bearer x"}, {"prompt": "the text"}):
        refused = {**document, "provenance": {**document["provenance"], **extra}}
        assert not validate(refused, "review", path).ok, extra
    assert not validate({**document, "reader": ""}, "review", path).ok
    assert not validate(
        {**document, "provenance": {"provider": "openai"}}, "review", path
    ).ok, "a provenance that cannot trace the reading is not one"


def test_a_panel_may_name_the_readers_of_a_remit(project: Path) -> None:
    from manuscript_guard.contracts._schema import read_structured, validate

    path = project / PANEL_2
    document = read_structured(path)
    document["reviewers"][0]["readers"] = [MODEL_A, MODEL_B]
    assert validate(document, "panel", path).ok
    for bad in ([], [MODEL_A, MODEL_A], [""], MODEL_A):
        document["reviewers"][0]["readers"] = bad
        assert not validate(document, "panel", path).ok, bad


# ---------------------------------------------------------------- found by the review of #128


@pytest.mark.parametrize(
    "name, content",
    [
        # `manuscript-guard review --files > ...` in Windows PowerShell 5 writes UTF-16.
        ("biostatistician.files.yaml", b"\xff\xfe" + "file_sha256:\n".encode("utf-16-le")),
        # A note saved in the Windows code page.
        (
            "biostatistician.notes.yaml",
            "note: relu apr\N{LATIN SMALL LETTER E WITH GRAVE}s la r"
            "\N{LATIN SMALL LETTER E WITH ACUTE}vision\n".encode("cp1252"),
        ),
        ("biostatistician.draft.yaml", b"summary: Fixed: not YAML\n"),
        ("biostatistician.date.yaml", b"seen_on: 2026-09-31\n"),
    ],
    ids=["utf-16", "cp1252", "not YAML", "an impossible date"],
)
def test_a_note_beside_a_record_that_cannot_be_read_does_not_take_the_gate_down(
    project: Path, name: str, content: bytes, capsys
) -> None:
    """`main` never opened these files. Opened and unreadable, they raised: `check` reported
    gate-errored and failed at every stage, and `manuscript-guard review` ended in a
    traceback."""
    from manuscript_guard.cli import main

    (project / "review" / "round-1" / name).write_bytes(content)
    report = report_for(project, submission=True)
    assert report.ok, report.render(project)
    unnamed = [f for f in report.findings if f.code == "reading-unnamed"]
    assert len(unnamed) == 1 and name in unnamed[0].message
    assert main(["check", str(project)]) == 0, capsys.readouterr().out[-800:]
    assert main(["review", str(project), "--submission"]) == 0


def test_a_folder_named_like_a_reading_is_nothing_to_the_gate(project: Path) -> None:
    (project / "review" / "round-1" / "biostatistician.attachments.yaml").mkdir()
    report = report_for(project, submission=True)
    assert report.ok and not report.findings, report.render(project)


def test_another_remits_reading_under_the_plain_name_answers_for_no_named_reader(
    project: Path,
) -> None:
    """The panel asks model A to read both remits of round two, and it read one. That
    record, copied over `desk-editor.yaml`, says `reviewer: clinical-reader` inside."""
    expect_readers(project, 2, "desk-editor", MODEL_A)
    theirs = add_reading(project, "clinical-reader", MODEL_A)
    assert "reading-missing" in failures(report_for(project, submission=True))

    shutil.copy(theirs, project / DESK)
    report = report_for(project, submission=True)
    assert "reading-missing" in failures(report)
    assert report.counts["review_rounds_complete"] == 1


def test_an_earlier_rounds_reading_under_the_plain_name_answers_for_no_named_reader(
    project: Path,
) -> None:
    edit_yaml(
        project_panel(project, 2),
        lambda d: d["reviewers"].append(
            {"id": "biostatistician", "remit": "the estimator", "readers": [MODEL_A]}
        ),
    )
    earlier = add_reading(project, "biostatistician", MODEL_A, number=1)
    shutil.copy(earlier, project / "review" / "round-2" / "biostatistician.yaml")
    report = report_for(project, submission=True)
    assert "reading-missing" in failures(report)


def test_two_readers_whose_names_make_one_file_name_are_reported(project: Path) -> None:
    """One file cannot hold two readings, so one reading answered for both, and the second
    reader could not file at all."""
    expect_readers(project, 2, "desk-editor", "openai/model.a", "openai/model-a")
    add_reading(project, "desk-editor", "openai/model.a")
    report = report_for(project, submission=True)
    [clash] = [f for f in report.failures if f.code == "duplicate-reader"]
    assert "openai/model.a" in clash.message and "openai/model-a" in clash.message
    assert report.counts["review_rounds_complete"] == 1


def test_names_that_differ_only_in_vowel_signs_are_two_readers(project: Path) -> None:
    """In Devanagari and Thai a vowel is a mark on the consonant. With the marks dropped
    from the file name, Reena and Raina were one file, and so one reader."""
    reena = "\N{DEVANAGARI LETTER RA}\N{DEVANAGARI VOWEL SIGN II}\N{DEVANAGARI LETTER NA}" \
        "\N{DEVANAGARI VOWEL SIGN AA}"
    raina = "\N{DEVANAGARI LETTER RA}\N{DEVANAGARI VOWEL SIGN AI}\N{DEVANAGARI LETTER NA}" \
        "\N{DEVANAGARI VOWEL SIGN AA}"
    expect_readers(project, 2, "desk-editor", reena, raina)
    first = add_reading(project, "desk-editor", reena)
    report = report_for(project, submission=True)
    assert [f.code for f in report.failures if "desk-editor" in f.message] == ["reading-missing"]
    second = add_reading(project, "desk-editor", raina)
    assert first != second
    assert report_for(project, submission=True).ok


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("\N{FULLWIDTH LATIN SMALL LETTER A}lice", "alice"),
        ("model-\N{ARABIC-INDIC DIGIT ONE}", "model-1"),
        ("Strau\N{LATIN SMALL LETTER SHARP S}", "Strauss"),
    ],
)
def test_a_readers_name_is_not_folded_beyond_its_composition(
    project: Path, one: str, other: str
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A reader's name is compared as it is composed,
    and not otherwise folded"): a full-width letter, a digit of another script and `ß` are
    not their ordinary, ASCII or `ss` forms, so the two names are two readers, each filed
    apart, and one filed leaves the other missing. Where the file system folds the two
    names to one file, as macOS's does `ß` and `ss`, the second reading is refused as one
    already filed."""
    expect_readers(project, 2, "desk-editor", one, other)
    first = add_reading(project, "desk-editor", one)
    report = report_for(project, submission=True)
    assert [f.code for f in report.failures if "desk-editor" in f.message] == ["reading-missing"]
    loaded, _ = load_project(project)
    if reading_path(loaded, 2, "desk-editor", other).exists():
        with pytest.raises(RecordError, match="already exists"):
            add_reading(project, "desk-editor", other)
        return
    second = add_reading(project, "desk-editor", other)
    assert first != second
    assert report_for(project, submission=True).ok


def test_a_readers_name_composed_and_decomposed_is_one_reader(project: Path) -> None:
    """The other side of "A reader's name is compared as it is composed, and not otherwise
    folded": the same name composed and decomposed is folded to one, so a panel naming both
    is `duplicate-reader`."""
    composed = "Ren\N{LATIN SMALL LETTER E WITH ACUTE}e"
    decomposed = unicodedata.normalize("NFD", composed)
    assert composed != decomposed
    expect_readers(project, 2, "desk-editor", composed, decomposed)
    add_reading(project, "desk-editor", composed)
    report = report_for(project, submission=True)
    assert "duplicate-reader" in failures(report)


def test_a_file_name_stored_decomposed_is_still_that_readers(project: Path) -> None:
    """Some file systems store an accented letter as the letter and its mark, and a zip made
    there carries the name that way."""
    import unicodedata

    reader = "Ren\N{LATIN SMALL LETTER E WITH ACUTE}e Dupont"
    path = add_reading(project, "desk-editor", reader)
    decomposed = path.with_name(unicodedata.normalize("NFD", path.name))
    assert decomposed.name != path.name
    path.rename(decomposed)
    report = report_for(project, submission=True)
    assert report.ok, report.render(project)
    assert report.counts["review_readings"] == 6


def test_a_reading_that_cannot_be_parsed_is_refused_and_says_so(project: Path) -> None:
    """It names its reader on a line of its own, so it is a reading and not a note. What it
    held, unanswered findings included, cannot be read, so the round is not finished."""
    path = add_reading(project, "desk-editor", MODEL_A)
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "findings: []", "summary: Fixed: it says reporting now.\nfindings: []"
        ),
        encoding="utf-8",
    )
    report = report_for(project, submission=True)
    unreadable = [f for f in report.failures if f.code == "reading-unreadable"]
    assert len(unreadable) == 1
    assert path.name in unreadable[0].message and "names no reader" not in unreadable[0].message
    assert "reading-unnamed" not in codes(report)
    assert report.counts["review_rounds_complete"] == 1
    assert not report_for(project).ok, "a draft is told too: the findings in it are unread"


def test_an_unreadable_file_under_a_named_readers_name_is_refused(project: Path) -> None:
    """Nothing in it can be read, and nothing needs to be: its name is the name the panel
    asked for."""
    expect_readers(project, 2, "desk-editor", MODEL_A)
    (project / DESK_A).write_bytes(b"\xff\xfe" + "verdict: pass\n".encode("utf-16-le"))
    report = report_for(project, submission=True)
    assert "reading-unreadable" in failures(report)
    assert "reading-missing" not in codes(report), "one finding for one fault"
    assert report.counts["review_rounds_complete"] == 1


def test_a_misfiled_reading_leaves_the_round_unfinished_with_no_readers_named(
    project: Path,
) -> None:
    edit_yaml(add_reading(project, "desk-editor", MODEL_A), lambda d: d.update(round=1))
    report = report_for(project, submission=True)
    assert "reading-misfiled" in failures(report)
    assert "review-missing" not in codes(report), "the remit was read, by the plain record"
    assert report.counts["review_rounds_complete"] == 1


def test_a_remit_with_only_a_refused_record_is_not_also_called_missing(project: Path) -> None:
    """One finding for one fault: the file is there, and what is wrong with it is said."""
    (project / DESK).unlink()
    edit_yaml(add_reading(project, "desk-editor", MODEL_A), lambda d: d.update(round=1))
    report = report_for(project, submission=True)
    assert "reading-misfiled" in failures(report)
    assert "review-missing" not in codes(report)


def test_the_files_a_named_reading_lists_count_towards_coverage(project: Path) -> None:
    """Hand records scoped to the paper alone leave the supplement on nobody's list. A named
    reading that lists every file covers it; one that lists none read the whole manuscript."""
    from manuscript_guard.gates.review import file_digests

    digests = file_digests(load_project(project)[0])
    scope_reviews(project, {"main.md": digests["main.md"]})
    assert "review-uncovered" in failures(report_for(project, submission=True))

    first = add_reading(project, "biostatistician", MODEL_A, number=1)
    second = add_reading(project, "desk-editor", MODEL_A)
    report = report_for(project, submission=True)
    assert "review-uncovered" not in codes(report), report.render(project)

    for path in (first, second):
        edit_yaml(path, lambda d: d.pop("file_sha256"))
    assert "review-uncovered" not in codes(report_for(project, submission=True))


def test_a_stale_named_reading_outdates_its_round(project: Path) -> None:
    """Only the model read the new file, so only its reading goes stale when that changes."""
    from manuscript_guard.gates.review import file_digests

    before = file_digests(load_project(project)[0])
    _main, discussion = split_manuscript(project)
    scope_reviews(project, before)
    add_reading(project, "biostatistician", MODEL_A, number=1)
    add_reading(project, "desk-editor", MODEL_A)
    report = report_for(project, submission=True)
    assert report.ok, report.render(project)

    discussion.write_text(discussion.read_text(encoding="utf-8") + "\nMore.\n", encoding="utf-8")
    report = report_for(project, submission=True)
    stale = [f for f in report.failures if f.code == "review-stale"]
    assert len(stale) == 2 and all(MODEL_A in f.message for f in stale)
    assert report.counts["review_rounds_complete"] == 0


def test_a_reader_is_the_same_reader_however_the_name_is_punctuated(project: Path) -> None:
    """The file is named by the reader's name with its punctuation folded, so the panel's
    `Dr. Tanaka` and a reading filed as `Dr Tanaka` are one reader. Matched letter for
    letter, the gate asked for a file that existed and `--record` refused to write it."""
    expect_readers(project, 2, "desk-editor", "Dr. Tanaka", "OpenAI/Model-A")
    add_reading(project, "desk-editor", "Dr Tanaka")
    add_reading(project, "desk-editor", MODEL_A)
    report = report_for(project, submission=True)
    assert report.ok, report.render(project)


def test_a_reader_named_in_another_script_can_be_filed_and_found(project: Path) -> None:
    reader = "\N{CJK UNIFIED IDEOGRAPH-7530}\N{CJK UNIFIED IDEOGRAPH-4E2D} Taro"
    expect_readers(project, 2, "desk-editor", reader)
    assert "reading-missing" in failures(report_for(project, submission=True))
    path = add_reading(project, "desk-editor", reader)
    assert path.name == f"desk-editor.{reader[:2]}-taro.yaml"
    assert report_for(project, submission=True).ok


def test_a_file_with_no_readers_name_in_its_name_is_not_a_reading(project: Path) -> None:
    """`desk-editor..yaml` with `reader: "???"`: no reader's name makes that file name."""
    document = yaml.safe_load((project / DESK).read_text(encoding="utf-8"))
    document["reader"] = "???"
    path = project / "review" / "round-2" / "desk-editor..yaml"
    path.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")
    report = report_for(project, submission=True)
    assert report.ok
    assert [f.code for f in report.findings] == ["reading-unnamed"]
    assert report.counts["review_readings"] == 5


def test_a_panel_that_names_a_reader_with_no_letter_or_digit_says_so(project: Path) -> None:
    expect_readers(project, 2, "desk-editor", "???")
    report = report_for(project, submission=True)
    missing = [f for f in report.failures if f.code == "reading-missing"]
    assert len(missing) == 1 and "letter or a digit" in missing[0].hint


def test_the_status_says_how_many_major_findings_are_open(project: Path, capsys) -> None:
    from manuscript_guard.cli import main

    path = add_reading(project, "desk-editor", MODEL_A, verdict="major-revision")
    edit_yaml(
        path,
        lambda d: d["findings"].extend(
            [
                {"id": "f1", "severity": "major", "finding": "One."},
                {"id": "f2", "severity": "major", "finding": "Two.", "resolution": "Done."},
                {"id": "f3", "severity": "minor", "finding": "Three."},
            ]
        ),
    )
    assert main(["review", str(project)]) == 0
    out = capsys.readouterr().out
    line = next(line for line in out.splitlines() if MODEL_A in line and "findings" in line)
    assert "3 findings, 2 major (1 open)" in line
    plain = next(line for line in out.splitlines() if line.strip().startswith("biostatistician"))
    assert "1 major (0 open)" in plain


def test_what_a_record_may_keep_is_closed_at_every_level(project: Path) -> None:
    from manuscript_guard.contracts._schema import read_structured, validate

    path = project / DESK
    document = read_structured(path)
    provenance = {
        "provider": "openai",
        "model": "model-a",
        "prompt_sha256": "0" * 64,
        "tool_version": "0.2.420",
    }
    test = {"test": "x", "holds": True, "evidence": "y"}
    assert validate({**document, "provenance": provenance, "rejection_tests": [test]},
                    "review", path).ok
    for key in provenance:
        partial = {k: v for k, v in provenance.items() if k != key}
        assert not validate({**document, "provenance": partial}, "review", path).ok, key
    extra = {**test, "note": "z"}
    assert not validate({**document, "rejection_tests": [extra]}, "review", path).ok
    assert not validate({**document, "rejection_tests": [{"test": "x"}]}, "review", path).ok
