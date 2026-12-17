"""A reviewer's report drafted from a round, and the works it cites checked (DESIGN.md, "A
reviewer's report is drafted from its round, and the works it cites are checked").

`review --report FILE.md` writes the skeleton: the round's major and minor findings by remit,
each with its quote and its reader, and how the review was prepared, from the records and a
saved `audit --json`. `review --report-check FILE.md` holds the report's own citations to its
numbered References, each cited work to the registries under `--lookup`, and each citing
sentence to the passage of the work it rests on.

Every paper, report and passage here is made up. No test opens a connection but to the
loopback server of `test_audit_claims`, which stands in for the registries.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from test_audit_claims import DOI, registries  # noqa: F401 - the loopback registries

from manuscript_guard.cli import main
from manuscript_guard.gates.review import reading_slug

ROUND = 14
#: A heading of the example's, which a finding quotes for what is missing under it.
HEADING_QUOTE = "# Discussion"


# --------------------------------------------------------------------------- the round


def file_reading(root: Path, reviewer: str, findings: list[dict], *, verdict: str,
                 by: str, reading: str | None = None, seal: bool = True,
                 at: int = ROUND) -> Path:  # fmt: skip
    """A reading filed by hand in round `at`, 14 unless named, its findings written in and
    sealed."""
    named = ["--reading", reading] if reading else []
    assert main(["review", str(root), "--record", reviewer, "--round", str(at),
                 "--remit", f"what a {reviewer} notices", "--by", by,
                 "--verdict", verdict, *named]) == 0  # fmt: skip
    directory = root / "review" / f"round-{at}"
    stem = reviewer if reading is None else f"{reviewer}.{reading_slug(reading)}"
    path = directory / f"{stem}.yaml"
    assert path.exists(), sorted(p.name for p in directory.iterdir())
    dumped = yaml.safe_dump(findings, sort_keys=False, allow_unicode=True, width=10**6)
    text = path.read_text(encoding="utf-8").replace("findings: []\n", "findings:\n" + dumped)
    path.write_bytes(text.encode("utf-8"))
    if seal:
        assert main(["review", str(root), "--seal", reviewer, "--round", str(at),
                     *named]) == 0  # fmt: skip
    return path


def set_roles(root: Path, roles: dict[str, str]) -> None:
    panel = root / "review" / f"panel-{ROUND}.yaml"
    document = yaml.safe_load(panel.read_text(encoding="utf-8"))
    for reviewer in document["reviewers"]:
        if reviewer["id"] in roles:
            reviewer["role"] = roles[reviewer["id"]]
    panel.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")


STATISTICIAN = [
    {"id": "s1", "severity": "major", "where": "Discussion",
     "quote": HEADING_QUOTE, "finding": "The Discussion does not weigh chance."},
    {"id": "s2", "severity": "minor", "where": "Methods",
     "quote": "words that stand nowhere in the paper at all",
     "finding": "Name the software's version."},
    {"id": "s3", "severity": "comment", "finding": "The tables are clear."},
]  # fmt: skip
CLINICIAN = [
    {"id": "c1", "severity": "minor", "finding": "Define the outcome in the Abstract."},
]


@pytest.fixture
def round_14(project: Path) -> Path:
    file_reading(project, "statistician", STATISTICIAN, verdict="major-revision",
                 by="Ann Reader")  # fmt: skip
    file_reading(project, "clinician", CLINICIAN, verdict="minor-revision", by="Bo Reader")
    set_roles(project, {"statistician": "Statistician"})
    return project


def report_of(root: Path, tmp_path: Path, *flags: str, name: str = "report.md") -> str:
    target = tmp_path / name
    assert main(["review", str(root), "--report", str(target), *flags]) == 0
    return target.read_text(encoding="utf-8")


def section(text: str, heading: str) -> str:
    """The text under `heading` down to the next heading of its level or above."""
    level = heading.split(" ", 1)[0]
    lines = text.splitlines()
    start = lines.index(heading) + 1
    end = next((at for at in range(start, len(lines)) if lines[at].startswith("#")
                and len(lines[at].split(" ", 1)[0]) <= len(level)), len(lines))  # fmt: skip
    return "\n".join(lines[start:end])


# ------------------------------------------------------------------------- the skeleton


def test_each_remit_lists_its_major_then_minor_findings_with_quote_and_reader(
    round_14: Path, tmp_path: Path
) -> None:
    text = report_of(round_14, tmp_path, "--round", str(ROUND))
    statistician = section(text, "## Statistician")
    assert "what a statistician notices" in statistician
    major, minor = section(statistician, "### Major"), section(statistician, "### Minor")
    assert "The Discussion does not weigh chance." in major
    assert "Ann Reader" in major and "s1" in major
    assert f"> {HEADING_QUOTE}" in major and "Discussion" in major
    assert "Name the software's version." in minor and "s2" in minor
    assert "did not find this quote" in minor and "did not find" not in major
    assert "The tables are clear." not in text, "a comment is counted, not listed"
    clinician = section(text, "## clinician")
    assert "Define the outcome in the Abstract." in section(clinician, "### Minor")
    assert "Bo Reader" in clinician
    assert "### Major" not in clinician, "no heading over nothing"
    assert text.index("## Statistician") < text.index("## clinician"), "the panel's order"


def test_the_summary_and_the_prose_are_left_to_the_writer(round_14: Path, tmp_path) -> None:
    text = report_of(round_14, tmp_path)
    first = text.splitlines()[0]
    assert "manuscript-guard" in first and "yours" in first
    assert "## Summary" in text and "## References" in text
    assert "verified" not in text.lower(), "the tool never calls a number verified"


def test_the_panel_table_counts_each_reading_and_the_quotes_the_seal_found(
    round_14: Path, tmp_path: Path
) -> None:
    prepared = section(report_of(round_14, tmp_path), "## How this review was prepared")
    assert "| Reader | Remit | Verdict | Major | Minor | Comment | Quotes found |" in prepared
    assert "| Ann Reader | statistician | major-revision | 1 | 1 | 1 | 1 of 2 |" in prepared
    # The clinician's finding quotes nothing: a person's finding that quotes nothing is in
    # neither list, and the seal looked for none.
    assert "| Bo Reader | clinician | minor-revision | 0 | 1 | 0 | none quoted |" in prepared
    assert f"Round {ROUND}" in prepared


def test_a_reading_with_no_seal_says_so_and_its_quotes_are_not_counted(
    project: Path, tmp_path: Path
) -> None:
    file_reading(project, "statistician", STATISTICIAN, verdict="major-revision",
                 by="Ann Reader", seal=False)  # fmt: skip
    prepared = section(report_of(project, tmp_path), "## How this review was prepared")
    assert "| Ann Reader | statistician | major-revision | 1 | 1 | 1 | not sealed |" in prepared


def test_a_named_reading_is_said_under_its_reader(project: Path, tmp_path: Path) -> None:
    file_reading(project, "statistician", STATISTICIAN[:1], verdict="major-revision",
                 by="Ann Reader", reading="ollama/model-a")  # fmt: skip
    text = report_of(project, tmp_path)
    assert "ollama/model-a" in section(text, "## statistician")
    assert "| ollama/model-a | statistician |" in text


def test_the_round_is_the_last_with_a_panel_unless_one_is_named(
    round_14: Path, tmp_path: Path
) -> None:
    assert f"Round {ROUND}" in report_of(round_14, tmp_path, name="last.md")
    earlier = report_of(round_14, tmp_path, "--round", "13", name="thirteen.md")
    assert "Round 13" in earlier and "Ann Reader" not in earlier


def test_the_same_round_gives_the_same_bytes(round_14: Path, tmp_path: Path) -> None:
    assert report_of(round_14, tmp_path, name="a.md") == report_of(round_14, tmp_path,
                                                                    name="b.md")


def test_only_a_later_round_says_whether_its_readers_were_kept_from_earlier_findings(
    project: Path, tmp_path: Path
) -> None:
    """Round 1 of #1114: the panel's `blinded` was said "read blind" or "not blinded", which
    an editor reads as whose names the readers saw. It records whether a later round's
    readers were kept from the earlier rounds' findings, and a first round has none."""
    file_reading(project, "clinician", CLINICIAN, verdict="minor-revision", by="Bo Reader",
                 at=1)  # fmt: skip
    first = report_of(project, tmp_path, "--round", "1", name="first.md")
    assert "blind" not in first.lower() and "earlier rounds" not in first
    file_reading(project, "clinician", CLINICIAN, verdict="minor-revision", by="Bo Reader")
    later = report_of(project, tmp_path, name="later.md")
    assert "its readers not kept from the earlier rounds' findings" in later
    panel = project / "review" / f"panel-{ROUND}.yaml"
    document = yaml.safe_load(panel.read_text(encoding="utf-8"))
    panel.write_text(yaml.safe_dump({**document, "blinded": True}, sort_keys=False),
                     encoding="utf-8")  # fmt: skip
    kept = report_of(project, tmp_path, name="kept.md")
    assert "its readers kept from the earlier rounds' findings" in kept
    assert "blind" not in later.lower() + kept.lower()


# ---------------------------------------------------------- the audit's figures, if given

PAPER = (
    "# A made-up cohort\n\n"
    "## Abstract\n\n"
    "Of 40 patients, 12 (30%) had the outcome.\n\n"
    "## Results\n\n"
    "Of 40 patients, 12 (30%) had the outcome in 2019 [1].\n\n"
    "## References\n\n"
    f"1. Example A. A cohort. J Ex. 2019;1:1-10. doi:{DOI}\n"
)


def saved_audit(tmp_path: Path, capsys, *flags: str) -> Path:
    paper = tmp_path / "paper.md"
    paper.write_text(PAPER, encoding="utf-8")
    results = tmp_path / "results.csv"
    results.write_text("n,events,share\n40,12,0.30\n", encoding="utf-8")
    capsys.readouterr()
    main(["audit", str(paper), "--against", str(results), "--json", *flags])
    saved = tmp_path / "audit.json"
    saved.write_text(capsys.readouterr().out, encoding="utf-8")
    return saved


def test_the_audit_s_figures_come_from_its_saved_json(
    round_14: Path, tmp_path: Path, capsys
) -> None:
    saved = saved_audit(tmp_path, capsys)
    figures = json.loads(saved.read_text(encoding="utf-8"))
    prepared = section(report_of(round_14, tmp_path, "--audit", str(saved)),
                       "## How this review was prepared")  # fmt: skip
    counts = figures["counts"]
    assert (f"{counts['numbers']} numbers read, {counts['classified']} of them set aside as "
            "conventions and references") in prepared
    worth = figures["what_a_match_is_worth"]
    assert f"{round(worth['integers_1_100'] * 100)}% of the integers from 1 to 100" in prepared
    assert worth["verdict"] in prepared
    assert f"{counts['reference_entries']} entr" in prepared
    assert "verified" not in prepared.lower()


def test_the_lookup_s_findings_are_counted_by_their_code(
    round_14: Path, tmp_path: Path, capsys, registries  # noqa: F811
) -> None:
    registries.answers["openalex"] = (200, {"id": "W1", "is_retracted": True,
                                            "title": "A cohort"})  # fmt: skip
    saved = saved_audit(tmp_path, capsys, "--lookup")
    prepared = section(report_of(round_14, tmp_path, "--audit", str(saved)),
                       "## How this review was prepared")  # fmt: skip
    assert "reference-retracted: 1" in prepared


def test_an_audit_saved_by_windows_powershell_in_utf_16_is_read(
    round_14: Path, tmp_path: Path, capsys
) -> None:
    """Round 1 of #1114: `audit --json > audit.json` in Windows PowerShell 5.1 writes UTF-16
    with its byte-order mark, which was refused as not JSON."""
    saved = saved_audit(tmp_path, capsys)
    counts = json.loads(saved.read_text(encoding="utf-8"))["counts"]
    saved.write_bytes(saved.read_text(encoding="utf-8").encode("utf-16"))
    prepared = section(report_of(round_14, tmp_path, "--audit", str(saved)),
                       "## How this review was prepared")  # fmt: skip
    assert f"{counts['numbers']} numbers read" in prepared


def test_without_the_audit_its_figures_are_said_not_given(round_14: Path, tmp_path) -> None:
    prepared = section(report_of(round_14, tmp_path), "## How this review was prepared")
    assert "--audit" in prepared and "not given" in prepared


# ------------------------------------------------------------------------- refusals


def refused(root: Path, *argv: str, capsys) -> str:
    capsys.readouterr()
    assert main(["review", str(root), *argv]) == 2
    return capsys.readouterr().err


def test_the_report_is_written_once_and_never_over_a_file(
    round_14: Path, tmp_path: Path, capsys
) -> None:
    target = tmp_path / "report.md"
    target.write_text("my own words\n", encoding="utf-8")
    assert "there already" in refused(round_14, "--report", str(target), capsys=capsys)
    assert target.read_text(encoding="utf-8") == "my own words\n"
    assert ".md" in refused(round_14, "--report", str(tmp_path / "r.docx"), capsys=capsys)
    assert "folder" in refused(round_14, "--report", str(tmp_path / "no" / "r.md"),
                               capsys=capsys)  # fmt: skip


def test_a_round_with_no_panel_or_no_reading_is_refused(
    round_14: Path, tmp_path: Path, capsys
) -> None:
    said = refused(round_14, "--report", str(tmp_path / "r.md"), "--round", "99",
                   capsys=capsys)  # fmt: skip
    assert "99" in said and not (tmp_path / "r.md").exists()


def test_a_file_that_is_no_audit_s_json_is_refused(
    round_14: Path, tmp_path: Path, capsys
) -> None:
    other = tmp_path / "other.json"
    other.write_text('{"not": "an audit"}', encoding="utf-8")
    said = refused(round_14, "--report", str(tmp_path / "r.md"), "--audit", str(other),
                   capsys=capsys)  # fmt: skip
    assert "audit" in said and not (tmp_path / "r.md").exists()


def test_the_skeleton_says_on_stderr_that_it_quotes_the_paper(
    round_14: Path, tmp_path: Path, capsys
) -> None:
    capsys.readouterr()
    assert main(["review", str(round_14), "--report", str(tmp_path / "r.md")]) == 0
    assert "quotes the manuscript" in capsys.readouterr().err


# ------------------------------------------------------------ the report's own references

PMID = "31000001"
ABSTRACT_TEXT = ("Background: we followed a made-up cohort. Results: higher doses were "
                 "associated with a lower rate of falls in older adults.")  # fmt: skip
CITING = "Earlier work found a lower rate of falls at higher doses [1]."
REPORT = (
    "# Report\n\n"
    "## Summary\n\n"
    "The paper asks a fair question. " + CITING + "\n\n"
    "The trial registry is the one named in the protocol [2].\n\n"
    "## References\n\n"
    f"1. Example A. A cohort. J Ex. 2019;1:1-10. doi:{DOI}\n"
    f"2. Jones K. A trial. BMJ 2020;370:m1. PMID: {PMID}\n"
)
GOOD_PASSAGES = [
    {"sentence": CITING, "cites": 1,
     "passage": "higher doses were associated with a lower rate of falls", "from": "abstract"},
    {"sentence": "The trial registry is the one named in the protocol [2].", "cites": 2,
     "from": "record", "why": "a protocol of 2020 whose abstract does not name its registry"},
]  # fmt: skip


def europepmc(path: str) -> tuple[int, dict]:
    """Europe PMC with an abstract for the DOI and none for the PMID."""
    from urllib.parse import parse_qs, urlsplit

    query = parse_qs(urlsplit(path).query)["query"][0]
    if DOI in query:
        item = {"id": "1", "source": "MED", "doi": DOI, "title": "A cohort.",
                "pubYear": "2019", "abstractText": ABSTRACT_TEXT}  # fmt: skip
    else:
        item = {"id": PMID, "source": "MED", "pmid": PMID, "title": "A trial."}
    return 200, {"hitCount": 1, "resultList": {"result": [item]}}


def written(tmp_path: Path, text: str = REPORT, passages: list[dict] | None = None) -> Path:
    report = tmp_path / "report.md"
    report.write_text(text, encoding="utf-8")
    if passages is not None:
        (tmp_path / "report.passages.yaml").write_text(yaml.safe_dump(
            {"schema": "manuscript-guard/report-passages/1", "passages": passages},
            sort_keys=False, allow_unicode=True), encoding="utf-8")  # fmt: skip
    return report


def checked(tmp_path: Path, report: Path, *flags: str, capsys) -> tuple[int, str]:
    capsys.readouterr()
    code = main(["review", str(tmp_path), "--report-check", str(report), *flags])
    return code, capsys.readouterr().out


@pytest.fixture
def looked(registries):  # noqa: F811
    registries.answers["europepmc"] = europepmc
    return registries


def test_a_clean_report_passes_with_every_work_looked_up_and_each_passage_found(
    tmp_path: Path, looked, capsys
) -> None:
    code, out = checked(tmp_path, written(tmp_path, passages=GOOD_PASSAGES), "--lookup",
                        capsys=capsys)  # fmt: skip
    assert code == 0, out
    assert "only the bibliographic record" in out and "does not name its registry" in out
    assert "verified" not in out.lower()


def test_a_citation_with_no_entry_fails(tmp_path: Path, looked, capsys) -> None:
    text = REPORT.replace("named in the protocol [2]", "named in the protocol [3]")
    code, out = checked(tmp_path, written(tmp_path, text), "--lookup", capsys=capsys)
    assert code == 1
    assert "report-citation-no-entry" in out and "3" in out


def test_without_lookup_every_cited_work_is_not_looked_up(tmp_path: Path, capsys) -> None:
    code, out = checked(tmp_path, written(tmp_path, passages=GOOD_PASSAGES), capsys=capsys)
    assert code == 1
    assert out.count("report-reference-not-looked-up") == 2


def test_a_work_no_registry_knows_is_not_looked_up(tmp_path: Path, looked, capsys) -> None:
    looked.answers["crossref"] = (404, {})
    looked.answers["openalex"] = (404, {})
    looked.answers["datacite"] = (404, {})
    looked.answers["doi_org"] = (404, {})
    code, out = checked(tmp_path, written(tmp_path, passages=GOOD_PASSAGES), "--lookup",
                        capsys=capsys)  # fmt: skip
    assert code == 1
    assert "report-reference-not-looked-up" in out and "entry 1" in out


def test_a_retracted_cited_work_fails(tmp_path: Path, looked, capsys) -> None:
    looked.answers["openalex"] = (200, {"id": "W1", "is_retracted": True, "title": "A cohort"})
    code, out = checked(tmp_path, written(tmp_path, passages=GOOD_PASSAGES), "--lookup",
                        capsys=capsys)  # fmt: skip
    assert code == 1
    assert "report-reference-retracted" in out


def test_a_dry_run_lists_what_would_be_sent_and_sends_nothing(
    tmp_path: Path, looked, capsys
) -> None:
    code, out = checked(tmp_path, written(tmp_path, passages=GOOD_PASSAGES), "--lookup",
                        "--dry-run", capsys=capsys)  # fmt: skip
    assert looked.seen == []
    assert code == 1, "a dry run looks up nothing"
    assert DOI in out and PMID in out and "Europe PMC" in out
    assert "sent nothing" in out
    assert out.count("report-reference-not-looked-up") == 2
    assert "a dry run sends nothing" in out


def test_a_dry_run_still_fails_a_citation_with_no_entry(tmp_path: Path, looked, capsys) -> None:
    """Round 1 of #1114: a dry run returned before any finding, so a citation with no entry
    exited 0. It checks what a check without `--lookup` checks."""
    text = REPORT.replace("named in the protocol [2]", "named in the protocol [3]")
    code, out = checked(tmp_path, written(tmp_path, text, GOOD_PASSAGES), "--lookup",
                        "--dry-run", capsys=capsys)  # fmt: skip
    assert looked.seen == []
    assert code == 1
    assert "report-citation-no-entry" in out and "[3]" in out


def test_dry_run_and_cache_go_with_lookup(tmp_path: Path, capsys) -> None:
    report = written(tmp_path, passages=GOOD_PASSAGES)
    for flags in (["--dry-run"], ["--lookup-cache", str(tmp_path / "kept")]):
        capsys.readouterr()
        assert main(["review", str(tmp_path), "--report-check", str(report), *flags]) == 2
        assert "--lookup" in capsys.readouterr().err


def test_a_passages_file_named_and_not_there_is_refused(tmp_path: Path, capsys) -> None:
    """Round 1 of #1114: a mistyped `--passages` read as a file with no passage, and every
    citing sentence then failed as having none."""
    report = written(tmp_path, passages=GOOD_PASSAGES)
    said = refused(tmp_path, "--report-check", str(report), "--passages",
                   str(tmp_path / "report.pasages.yaml"), capsys=capsys)  # fmt: skip
    assert "--passages" in said and "report.pasages.yaml" in said


def test_a_work_one_registry_knows_and_another_did_not_answer_about_is_warned(
    tmp_path: Path, looked, capsys
) -> None:
    """Round 1 of #1114: a work Crossref knew counted as looked up, and OpenAlex's silence
    was dropped, though OpenAlex is where a retraction is read."""
    looked.answers["openalex"] = (503, {})
    code, out = checked(tmp_path, written(tmp_path, passages=GOOD_PASSAGES), "--lookup",
                        capsys=capsys)  # fmt: skip
    assert code == 0, out
    assert "report-reference-partly-looked-up" in out and "did not answer" in out
    assert "report-reference-not-looked-up" not in out


# A finding's quote as the skeleton writes it, and a reviewer's quotation of the paper.
QUOTED = ("## Major points\n\n"
          "1. The rise is not tested (Ann Reader, s1).\n\n"
          "   > Rates rose after the change [12].\n\n"
          "> As the authors put it (Smith et al., 2020), the rise was steep [1].\n\n")  # fmt: skip


def test_a_quoted_line_is_the_paper_s_and_its_citations_are_not_the_report_s(
    tmp_path: Path, looked, capsys
) -> None:
    """Round 1 of #1114: a number in brackets in a quote of the paper was held to the
    reviewer's References ([12], no entry), and a quote citing by author and year made the
    report's citations unread. A line of a block quote is the paper's."""
    text = REPORT.replace("## References", QUOTED + "## References")
    code, out = checked(tmp_path, written(tmp_path, text, GOOD_PASSAGES), "--lookup",
                        capsys=capsys)  # fmt: skip
    assert code == 0, out
    for code_said in ("report-citation-no-entry", "report-citations-unread",
                      "report-passage-missing"):  # fmt: skip
        assert code_said not in out


def test_the_lines_after_a_quote_keep_their_numbers(tmp_path: Path, looked, capsys) -> None:
    text = REPORT.replace("## References", QUOTED + "A sentence cites [7].\n\n## References")
    line = text.splitlines().index("A sentence cites [7].") + 1
    code, out = checked(tmp_path, written(tmp_path, text, GOOD_PASSAGES), "--lookup",
                        capsys=capsys)  # fmt: skip
    assert code == 1
    assert f"report.md:{line} report-citation-no-entry" in out


@pytest.mark.parametrize(("typed", "first", "marked"), [
    ("The effect held at p\n> 0.05 in the cohort of [9].", 0, [1]),
    ("The effect held at p\n   > 0.05 and p\n   > 0.01 in the cohort of [9].", 0, [1, 2]),
    ("The authors write:\n> Rates rose after the change [9].", 0, [1]),
    ("1. The rise is not tested.\n   > Rates rose after the change [9].", 1, [1]),
])  # fmt: skip
def test_a_line_opening_on_a_mark_under_the_report_s_own_is_the_report_s(
    tmp_path: Path, looked, capsys, typed: str, first: int, marked: list[int]
) -> None:
    """Round 2 of #1114: a hard-wrapped line of the reviewer's own that opened on ">" was
    left out as a quotation, and its citation of a work with no entry passed. Pandoc reads
    such a line as the paragraph's (`blank_before_blockquote`), and so do the check and the
    audit under it: the citing sentence is the paragraph's from its first line, unless a stop
    ends one before the line, and the check says of each such line it stands on why: a
    quotation needs a blank line above it."""
    text = REPORT.replace("## References", typed + "\n\n## References")
    opens = text.splitlines().index(typed.splitlines()[0]) + 1
    code, out = checked(tmp_path, written(tmp_path, text, GOOD_PASSAGES), "--lookup",
                        capsys=capsys)  # fmt: skip
    assert code == 1, out
    assert f"report.md:{opens + first} report-citation-no-entry" in out
    for line in marked:
        assert f"line {opens + line}: it opens on \">\" under a line of the report's own" in out
    assert "a quotation of the paper needs a blank line above it" in out


def test_the_sentence_of_a_line_opening_on_a_mark_is_the_paragraph_s(
    tmp_path: Path, looked, capsys
) -> None:
    """The audit reads a paragraph's line that opens on ">" as the paragraph's, as pandoc
    does, so the citing sentence is the paragraph's, not the line's (round 2 of #1114)."""
    text = REPORT.replace("## References", "The effect held at p\n> 0.05 in the cohort of "
                          "[9].\n\n## References")  # fmt: skip
    _code, out = checked(tmp_path, written(tmp_path, text, GOOD_PASSAGES), "--lookup",
                         capsys=capsys)  # fmt: skip
    assert "The effect held at p > 0.05 in the cohort of [9]." in out


#: Where a line opening on ">" opens a quotation and where it goes on with the paragraph
#: above it, each as pandoc reads it: the last line of each holds "[9]".
OPENS_A_QUOTATION = {
    "the first line": "> q [9].",
    "under a blank line": "Para.\n\n> q [9].",
    "a quotation's second line": "Para.\n\n> one\n> two [9].",
    "past a line without its mark": "Para.\n\n> one\nlazy\n> three [9].",
    "past a line with a list's marker": "> one\n- two\n> three [9].",
    "nested": "Para.\n\n> > q [9].",
    "under a heading": "# Head\n> q [9].",
    "under a heading's underline": "Head\n====\n> q [9].",
    "under a dash underline": "Prose\n-\n> q [9].",
    "under a rule": "Para.\n\n---\n> q [9].",
    "under a heading after a blank line": "Prose\n\n# Head\n> q [9].",
    "under a fence": "```\ncode\n```\n> q [9].",
    "under a fence that ends a paragraph's code": "Prose\n```\ncode\n```\n> q [9].",
    "under a tilde fence": "~~~\ncode\n~~~\n> q [9].",
    "in a list item under a blank line": "1. A finding.\n\n   > q [9].",
    "under a heading in a list item": "1. Item\n\n   ## Head\n   > q [9].",
    "in a list item past a line without its mark": "1. Item\n\n   > one\n   lazy\n   > two [9].",
    "after an earlier quotation": "> one\n\n> two [9].",
}
GOES_ON = {
    "a hard wrap": "The effect held at p\n> 0.05 in the cohort of [9].",
    "two hard wraps": "Prose\n> a\n> b [9].",
    "indented": "Prose\n   > 0.05 [9].",
    "under a lead-in": "The authors write:\n> q [9].",
    "under a list item's line": "1. A finding.\n   > q [9].",
    "under an item at the margin": "- An item.\n> q [9].",
    "after a quotation and a paragraph": "> quote\n\nProse\n> 0.05 [9].",
    "under a hash in a paragraph": "Prose\n# of cases\n> 0.05 [9].",
    "under a hash with no space": "#Head\n> q [9].",
    "under stars in a paragraph": "Prose\n* * *\n> q [9].",
    "under underscores in a paragraph": "Prose\n___\n> q [9].",
    "under dashes under two lines": "One\nTwo\n---\n> q [9].",
    "under equals after a blank line": "Para.\n\n===\n> q [9].",
    "under a heading indented too far": "1. Item\n\n      ## Head\n   > q [9].",
}
#: Where pandoc opens a quotation and the check reads the line as the report's (Known gaps).
OPENS_ONLY_FOR_PANDOC = {
    "under a comment": "<!-- note -->\n> q [9].",
    "under a table": "| a | b |\n|---|---|\n| 1 | 2 |\n> q [9].",
    "under a fenced div": "::: note\ntext\n:::\n> q [9].",
    "under a line block": "| a line\n> q [9].",
    "on a list item's marker": "- > q [9].",
}


def _last_quoted(typed: str) -> bool:
    from manuscript_guard.reviewer_report.check import quoted_lines

    return quoted_lines(typed.splitlines(keepends=True))[-1]


def _pandoc_quotes(typed: str) -> bool:
    """Whether pandoc reads the "[9]." of `typed` in a block quote."""
    import subprocess

    read = json.loads(subprocess.run(
        ["pandoc", "-f", "markdown", "-t", "json"], input=typed + "\n", capture_output=True,
        text=True, encoding="utf-8", check=True, timeout=60).stdout)  # fmt: skip

    def holds(node: object, quoted: bool) -> bool | None:
        if isinstance(node, dict):
            if node.get("t") == "Str" and node.get("c") == "[9].":
                return quoted
            return holds(node.get("c"), quoted or node.get("t") == "BlockQuote")
        for one in node if isinstance(node, list) else ():
            found = holds(one, quoted)
            if found is not None:
                return found
        return None

    found = holds(read["blocks"], False)
    assert found is not None, read
    return found


@pytest.mark.parametrize("typed", [*OPENS_A_QUOTATION.values(), *GOES_ON.values()],
                         ids=[*OPENS_A_QUOTATION, *GOES_ON])  # fmt: skip
def test_a_quotation_opens_where_pandoc_opens_one(typed: str) -> None:
    """Round 2 of #1114: a line opening on ">" is a quotation's where a block opens, as
    pandoc reads it (`blank_before_blockquote`), and goes on with a paragraph under one of
    its lines."""
    assert _last_quoted(typed) == (typed in OPENS_A_QUOTATION.values())


@pytest.mark.skipif(__import__("shutil").which("pandoc") is None,
                    reason="pandoc is not installed")  # fmt: skip
@pytest.mark.parametrize("typed", [*OPENS_A_QUOTATION.values(), *GOES_ON.values(),
                                   *OPENS_ONLY_FOR_PANDOC.values()],
                         ids=[*OPENS_A_QUOTATION, *GOES_ON, *OPENS_ONLY_FOR_PANDOC])  # fmt: skip
def test_pandoc_reads_each_case_as_written_here(typed: str) -> None:
    assert _pandoc_quotes(typed) == (typed not in GOES_ON.values())


@pytest.mark.parametrize("typed", OPENS_ONLY_FOR_PANDOC.values(), ids=OPENS_ONLY_FOR_PANDOC)
def test_a_line_opening_on_a_mark_under_a_comment_table_div_or_line_block_is_the_report_s(
    typed: str,
) -> None:
    """Known gaps: pandoc opens a quotation there, and the check reads the report's line."""
    assert not _last_quoted(typed)


# ------------------------------------------------------------------------- the passages


def test_a_citing_sentence_with_no_passage_fails(tmp_path: Path, looked, capsys) -> None:
    code, out = checked(tmp_path, written(tmp_path, passages=GOOD_PASSAGES[1:]), "--lookup",
                        capsys=capsys)  # fmt: skip
    assert code == 1
    assert "report-passage-missing" in out and "entry 1" in out


def test_no_passages_file_is_every_citing_sentence_without_one(
    tmp_path: Path, looked, capsys
) -> None:
    code, out = checked(tmp_path, written(tmp_path), "--lookup", capsys=capsys)
    assert code == 1
    assert out.count("report-passage-missing") == 2


def test_a_passage_retyped_and_not_in_the_abstract_fails(tmp_path: Path, looked, capsys) -> None:
    retyped = [{**GOOD_PASSAGES[0], "passage": "higher doses prevented falls in older adults"},
               GOOD_PASSAGES[1]]  # fmt: skip
    code, out = checked(tmp_path, written(tmp_path, passages=retyped), "--lookup",
                        capsys=capsys)  # fmt: skip
    assert code == 1
    assert "report-passage-not-in-source" in out


def test_a_passage_from_an_abstract_europe_pmc_does_not_hold_is_unchecked(
    tmp_path: Path, looked, capsys
) -> None:
    from_abstract = [GOOD_PASSAGES[0], {**GOOD_PASSAGES[1], "from": "abstract",
                                        "passage": "a trial of a made-up drug"}]  # fmt: skip
    code, out = checked(tmp_path, written(tmp_path, passages=from_abstract), "--lookup",
                        capsys=capsys)  # fmt: skip
    assert code == 1
    assert "report-passage-unchecked" in out and "no abstract" in out


def test_a_passage_from_a_stored_copy_is_looked_for_in_it(
    tmp_path: Path, looked, capsys
) -> None:
    stored = tmp_path / "literature" / "jones2020.txt"
    stored.parent.mkdir()
    stored.write_text("Methods. The trial was registered as ISRCTN00000000 before its start.",
                      encoding="utf-8")  # fmt: skip
    passages = [GOOD_PASSAGES[0], {**GOOD_PASSAGES[1], "from": "literature/jones2020.txt",
                                   "passage": "The trial was registered as ISRCTN00000000"}]
    code, out = checked(tmp_path, written(tmp_path, passages=passages), "--lookup",
                        capsys=capsys)  # fmt: skip
    assert code == 0, out
    passages[1]["passage"] = "The trial was never registered at all"
    (tmp_path / "report.passages.yaml").unlink()
    code, out = checked(tmp_path, written(tmp_path, passages=passages), "--lookup",
                        capsys=capsys)  # fmt: skip
    assert code == 1 and "report-passage-not-in-source" in out
    passages[1]["from"] = "literature/missing.pdf"
    (tmp_path / "report.passages.yaml").unlink()
    code, out = checked(tmp_path, written(tmp_path, passages=passages), "--lookup",
                        capsys=capsys)  # fmt: skip
    assert code == 1 and "report-passage-unchecked" in out


def test_a_sentence_that_claims_more_than_its_passage_is_warned(
    tmp_path: Path, looked, capsys
) -> None:
    """The overstatement found by hand on 2026-12-15, made up: the work found an association,
    the report says it showed an effect."""
    stronger = "Earlier work showed that higher doses prevent falls [1]."
    passages = [{**GOOD_PASSAGES[0], "sentence": stronger}, GOOD_PASSAGES[1]]
    code, out = checked(tmp_path, written(tmp_path, REPORT.replace(CITING, stronger),
                                          passages), "--lookup", capsys=capsys)  # fmt: skip
    assert "report-passage-claim" in out and "associated" in out
    assert code == 0, "a claim-strength finding is a warning (D2.1)"


def test_a_record_only_passage_needs_its_reason(tmp_path: Path, looked, capsys) -> None:
    unexplained = [GOOD_PASSAGES[0], {k: v for k, v in GOOD_PASSAGES[1].items() if k != "why"}]
    code, out = checked(tmp_path, written(tmp_path, passages=unexplained), "--lookup",
                        capsys=capsys)  # fmt: skip
    assert code == 1
    assert "report-passages-unreadable" in out


def test_a_passage_of_a_sentence_the_report_no_longer_has_is_stale(
    tmp_path: Path, looked, capsys
) -> None:
    passages = [*GOOD_PASSAGES, {**GOOD_PASSAGES[0], "sentence": "A sentence long gone [1]."}]
    code, out = checked(tmp_path, written(tmp_path, passages=passages), "--lookup",
                        capsys=capsys)  # fmt: skip
    assert code == 0, out
    assert "report-passage-stale" in out


def test_a_work_cited_beside_it_leaves_the_passage_on_its_sentence(
    tmp_path: Path, looked, capsys
) -> None:
    """A passage names its sentence by its words: the numbers in brackets are no part of
    them, so the work cited beside it, or none, leaves the passage where it was."""
    both = CITING.replace("[1]", "[1, 2]")
    passages = [GOOD_PASSAGES[0], {**GOOD_PASSAGES[1], "sentence": CITING},
                GOOD_PASSAGES[1]]  # fmt: skip
    code, out = checked(tmp_path, written(tmp_path, REPORT.replace(CITING, both), passages),
                        "--lookup", capsys=capsys)  # fmt: skip
    assert "report-passage-missing" not in out, out
    assert code == 0, out


@pytest.mark.parametrize(
    ("judgement", "code", "said"),
    [
        ({"support": "does-not", "judged_by": "Ann Reader", "judged_on": "2026-12-15"}, 1,
         "report-passage-does-not-support"),
        ({"support": "partly", "judged_by": "Ann Reader", "judged_on": "2026-12-15"}, 0,
         "report-passage-partly-supports"),
        ({"support": "supports", "judged_by": "Claude Code", "judged_on": "2026-12-15"}, 1,
         "report-judgement-not-human"),
    ],
)
def test_only_a_person_judges_a_passage(
    tmp_path: Path, looked, capsys, judgement: dict, code: int, said: str
) -> None:
    passages = [{**GOOD_PASSAGES[0], **judgement}, GOOD_PASSAGES[1]]
    got, out = checked(tmp_path, written(tmp_path, passages=passages), "--lookup",
                       capsys=capsys)  # fmt: skip
    assert said in out
    assert got == code, out


def test_a_report_that_cites_by_author_and_year_is_said_unread(
    tmp_path: Path, looked, capsys
) -> None:
    text = REPORT.replace(CITING, "Earlier work found a lower rate (Example et al., 2019).")
    code, out = checked(tmp_path, written(tmp_path, text, GOOD_PASSAGES), "--lookup",
                        capsys=capsys)  # fmt: skip
    assert code == 1
    assert "report-citations-unread" in out


def test_the_report_check_sends_only_the_report_s_own_identifiers(
    tmp_path: Path, looked, capsys
) -> None:
    """What is sent is the works the reviewer chose: their DOI and PMID, nothing of a
    sentence of the report."""
    checked(tmp_path, written(tmp_path, passages=GOOD_PASSAGES), "--lookup", capsys=capsys)
    sent = " ".join(looked.seen)
    assert "falls" not in sent and "fair" not in sent
    assert DOI in sent.replace("%2F", "/")
