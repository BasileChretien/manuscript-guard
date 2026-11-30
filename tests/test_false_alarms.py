"""The false-alarm page, docs/false-alarms.md, is the one its script draws from its counts.

`tools/corpus.py counts` writes the counts, docs/false-alarms.yaml, from a run of the corpus
of real papers and the verdicts on its findings; `tools/false_alarms.py` draws the page and
the README's line from them, with no corpus (Basile, 2026-11-25). With them it writes the
editor's records, `src/manuscript_guard/data/finding_records.json`, which `audit --editor`
reads: here held to the page's counts, so that the report and the page rest on one source, and
to counts only. The corpus stays outside
the repository, since its papers are other people's and its verdicts quote them, so the
counts must hold counts and nothing else. Here the committed page and line are held to the
committed counts, the counts to counts only, the shares and intervals to what they claim,
and `counts` is run over a made-up mini corpus in `tmp_path`.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parent.parent


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses look their module up there
    spec.loader.exec_module(module)
    return module


# The page's script under its own name, which the corpus tool imports from beside it.
page = _load("false_alarms", REPO / "tools" / "false_alarms.py")
tool = _load("corpus_tool_for_counts", REPO / "tools" / "corpus.py")


@pytest.fixture(scope="module")
def counts() -> dict:
    return page.load()


# ------------------------------------------------------------------ the committed page


def test_the_page_is_the_one_the_script_draws_from_the_counts() -> None:
    """It is committed, so counts drawn again that nobody drew the page from would leave it
    giving the old shares."""
    for path, text in page.drawn().items():
        on_disk = REPO / path
        assert on_disk.is_file(), f"{path} is missing: run python tools/false_alarms.py"
        assert on_disk.read_text("utf-8") == text, f"{path} is stale: run tools/false_alarms.py"


def test_the_readme_quotes_the_shares_the_counts_give_in_its_status(counts: dict) -> None:
    readme = (REPO / "README.md").read_text("utf-8")
    status = readme.split("\n## Status\n", 1)[1].split("\n## ", 1)[0]
    line = page.readme_line(page.Counts(counts))
    assert line in status.split("\n"), "the README's line is stale: run tools/false_alarms.py"
    assert page.with_line(readme, line) == readme


def test_the_page_is_linked_from_the_readme_and_the_corpus_page() -> None:
    assert "](docs/false-alarms.md)" in (REPO / "README.md").read_text("utf-8")
    assert "](false-alarms.md)" in (REPO / "docs" / "corpus.md").read_text("utf-8")


def test_the_committed_counts_hold_counts_only(counts: dict) -> None:
    page.check(counts)  # as `load` does; named here so that a reader finds it
    text = (REPO / "docs" / "false-alarms.yaml").read_text("utf-8")
    body = "\n".join(line for line in text.split("\n") if not line.startswith("#"))
    # Nothing of a sentence: no quotation mark of a message, no word run of prose.
    assert "message" not in body and "context" not in body and '"' not in body


def test_every_field_of_the_tuning_papers_has_its_name(counts: dict) -> None:
    fields = {said[1] for said in counts["tuning"]["papers"].values()}
    assert fields <= set(page.FIELDS), sorted(fields - set(page.FIELDS))
    sources = {said[2] for said in counts["tuning"]["papers"].values()}
    assert sources <= set(page.SOURCES), sorted(sources - set(page.SOURCES))


def test_the_held_out_papers_are_numbered_and_their_rows_name_no_code(counts: dict) -> None:
    held = counts.get("heldout")
    if held is None:
        pytest.skip("no held-out set measured yet")
    assert all(page.HELD.fullmatch(name) and said in page.FORMATS
               for name, said in held["papers"].items())  # fmt: skip
    assert all(len(row) == 5 and not page.CODE.fullmatch(str(row[1])) for row in held["strata"])
    drawn = page.page(page.Counts(counts))
    section = drawn.split("## Papers held out from the tuning", 1)[1].split("\n## ", 1)[0]
    assert "`G" not in section and "`audit/" not in section


# ------------------------------------------------------------ the counts hold counts only


def _corrupt(document: dict, how: str) -> dict:
    changed = copy.deepcopy(document)
    tuning = changed["tuning"]
    paper = next(iter(tuning["papers"]))
    if how == "a message in a row":
        tuning["strata"][0] = [*tuning["strata"][0][:3], "Studies show that", 1, 0]
    elif how == "a title beside a paper":
        tuning["papers"][paper] = [*tuning["papers"][paper], "A Study of Things"]
    elif how == "a field in words":
        tuning["papers"][paper] = ["docx", "a field of its own", "zenodo"]
    elif how == "a key of its own":
        tuning["sentences"] = ["Studies show that"]
    elif how == "more judged than given":
        row = tuning["strata"][0]
        tuning["strata"][0] = [*row[:3], row[3], row[3] + 1, 0]
    elif how == "a code of the held-out set":
        changed["heldout"]["strata"][0] = ["h01", "audit", "G6/ai-phrasing", 1, 1, 0]
    elif how == "a field of a held-out paper":
        changed["heldout"]["papers"]["h01"] = ["docx", "psych"]
    elif how == "a held-out paper by its slug":
        changed["heldout"]["papers"]["docx-psych-C3"] = "docx"
    elif how == "a reason in words":
        tuning["verdicts"]["left_out"] = {"studies show the moon is cheese": 1}
    elif how == "a field as a phrase":
        tuning["papers"][paper] = ["docx", "psychology-of-the-moon-trial", "zenodo"]
    elif how == "a source as a phrase":
        tuning["papers"][paper] = ["docx", "psych", "the-moon-is-cheese"]
    elif how == "a slug as a phrase":
        said = tuning["papers"].pop(paper)
        tuning["papers"]["studies-show-the-moon-is-cheese"] = said
        tuning["strata"] = [["studies-show-the-moon-is-cheese", *row[1:]] if row[0] == paper
                            else row for row in tuning["strata"]]
    elif how == "a run named in words":
        tuning["run"] = "the-moon-is-cheese"
    return changed


@pytest.mark.parametrize("how", ["a message in a row", "a title beside a paper",
                                 "a field in words", "a key of its own",
                                 "more judged than given", "a code of the held-out set",
                                 "a field of a held-out paper",
                                 "a held-out paper by its slug", "a reason in words",
                                 "a field as a phrase", "a source as a phrase",
                                 "a slug as a phrase", "a run named in words"])  # fmt: skip
def test_counts_that_hold_more_than_counts_are_refused(how: str) -> None:
    with pytest.raises(page.CountsError):
        page.check(_corrupt(MINI, how))


@pytest.mark.parametrize(("slug", "said"), [
    ("docx-agri-1", ["docx", "agri", "zenodo"]),
    ("md-sw-12", ["markdown", "sw", "joss"]),
    ("tex-cond-mat-stat-mech-1", ["latex", "cond-mat-stat-mech", "arxiv"]),
])  # fmt: skip
def test_a_paper_of_a_retired_held_out_set_is_named_by_its_number_alone(
    slug: str, said: list[str]
) -> None:
    """The first held-out set's papers joined the tuning corpus on 2026-11-27 under slugs with
    no window's letter, and `corpus.py counts` refused the run that holds them."""
    document = copy.deepcopy(MINI)
    document["tuning"]["papers"][slug] = said
    page.check(document)
    for odd in (slug.rsplit("-", 1)[0], f"{slug}b", f"{slug}-moon", slug.replace("-", "-a-", 1)):
        document["tuning"]["papers"] = {**MINI["tuning"]["papers"], odd: said}
        with pytest.raises(page.CountsError, match="not a name the counts may hold"):
            page.check(document)


# -------------------------------------------------------------- the shares and intervals


def test_a_share_weighs_each_paper_s_judged_warnings_by_all_it_gave() -> None:
    """Ten judged of a hundred, all true, and two of two, both false: 2 of the 12 judged
    are false, but 2 of the 102 warnings."""
    said = page.share([("a", 100, 10, 0), ("b", 2, 0, 2)])
    assert (said.warnings, said.true, said.false, said.papers) == (102, 10, 2, 2)
    assert said.share == pytest.approx(2 / 102)


def test_a_share_with_no_false_warning_still_has_an_interval() -> None:
    """Resampling papers whose judged warnings are all true gives nothing but 0%."""
    said = page.share([(f"p{n}", 2, 2, 0) for n in range(7)] + [("q", 1, 1, 0)])
    assert said.share == 0 and said.low == 0
    assert said.high == pytest.approx(page.wilson(0.0, 15)[1]) and said.high > 0.2


def test_false_alarms_in_one_paper_widen_the_interval_past_wilson_s() -> None:
    """Five false in one paper of ten: Wilson's interval at 5 of 50 is too narrow for
    papers drawn again."""
    rows = [(f"p{n}", 5, 5, 0) for n in range(9)] + [("bad", 5, 0, 5)]
    said = page.share(rows)
    assert said.share == pytest.approx(0.1)
    assert said.high > page.wilson(0.1, 50)[1] + 0.05


def test_the_same_counts_give_the_same_interval() -> None:
    rows = [(f"p{n}", 3 + n, 2, n % 2) for n in range(8)]
    assert page.share(rows) == page.share(list(reversed(rows)))


def test_every_interval_on_the_page_holds_its_share(counts: dict) -> None:
    measured = page.Counts(counts)
    for code in measured.codes():
        said = measured.code(code)
        assert said.low <= said.share <= said.high, code


@pytest.mark.parametrize(("rows", "shown"), [
    ([("a", 5, 3, 0), ("b", 5, 3, 0), ("c", 5, 3, 0)], False),  # 9 judged
    ([("a", 10, 5, 0), ("b", 10, 5, 0)], False),  # 10 judged, 2 papers
    ([("a", 5, 4, 0), ("b", 5, 3, 0), ("c", 5, 3, 0)], True),  # 10 judged, 3 papers
])  # fmt: skip
def test_a_share_is_given_from_ten_judged_warnings_from_three_papers(rows: list,
                                                                      shown: bool) -> None:
    assert page.share(rows).shown is shown


def test_a_code_under_the_bar_gets_its_counts_and_no_share() -> None:
    drawn = page.page(page.Counts(MINI))
    shares, few = drawn.split("## Codes with too few judged warnings")
    few = few.split("\n## ", 1)[0]
    assert "`G14/abbreviation-unused`" in shares
    assert "`G6/ai-phrasing`" in few and "`G6/ai-phrasing`" not in shares
    assert "| `G6/ai-phrasing` | audit, check | 6 | 2 | 1 | 1 | 1 |" in few


def test_audit_leads_and_check_s_main_code_is_named() -> None:
    measured = page.Counts(MINI)
    drawn = page.page(measured)
    in_all = drawn.split("## In all", 1)[1].split("\n## ", 1)[0]
    assert in_all.index("| `audit` |") < in_all.index("| `check` |")
    assert "`G7/reference-uncited`, so its share is mostly that code's" in in_all
    line = page.readme_line(measured)
    assert line.startswith(page.README_START + " were measured on 4 real papers with 0.2.503: "
                           "of the warnings `audit` gives about a paper, ")
    assert "most of them `G7/reference-uncited`" in line and "held out" in line


def test_given_by_names_every_command_that_gave_the_code(counts: dict) -> None:
    """A code's warnings add up every command that gave it, whether or not that command's
    warnings were judged, so "given by" names every one of them."""
    measured = page.Counts(counts)
    drawn = page.page(measured)
    for code in measured.codes():
        gave = {page.COMMANDS[report] for report, codes in counts["tuning"]["given"].items()
                if code in codes}  # fmt: skip
        cell = ", ".join(c for c in page.ORDER if c in gave)
        assert f"| `{code}` | {cell} | {page.number(measured.warnings(code=code))} |" in drawn


def test_the_pdfs_are_compared_by_the_shares_the_counts_give() -> None:
    """The tuning papers hold journals' PDFs as the held-out ones do, so the page says no
    more of them than the two shares."""
    measured = page.Counts(MINI)
    drawn = page.page(measured)
    tuning, held = measured.overall("audit", "pdf"), measured.held("audit", "pdf")
    assert (f"`audit`'s share false on the held-out PDFs was {page.percent(held.share)}, "
            f"against {page.percent(tuning.share)} on the tuning PDFs") in drawn
    assert "typeset them" not in drawn


def test_every_code_in_the_counts_is_one_the_package_writes(counts: dict) -> None:
    source = "\n".join(p.read_text("utf-8") for p in (REPO / "src").rglob("*.py"))
    codes = {code for codes in counts["tuning"]["given"].values() for code in codes}
    unwritten = sorted(c for c in codes if f'"{c.split("/", 1)[1]}"' not in source)
    assert not unwritten, f"no code of the package writes {unwritten}"


def test_the_readme_line_is_put_in_place_of_the_one_there() -> None:
    readme = "# R\n\n## Status\n\n- **False alarms** old\n- other\n"
    assert page.with_line(readme, "- **False alarms** new") == (
        "# R\n\n## Status\n\n- **False alarms** new\n- other\n")
    with pytest.raises(page.CountsError):
        page.with_line("# R\n", "- **False alarms** new")


#: A made-up counts file, as `counts` writes one: four papers, a code over the bar, one
#: under, a code that makes most of `check`'s warnings, and a held-out set.
MINI = {
    "tuning": {
        "run": "main-012345678", "commit": "0123456789abcdef0123456789abcdef01234567",
        "version": "0.2.503", "date": "2026-11-25",
        "verdicts": {"first": 20, "batches": 6, "left_out": {"verdict unclear": 1}},
        "papers": {"docx-psych-A1": ["docx", "psych", "osf:psyarxiv"],
                   "docx-med-A2": ["docx", "med", "zenodo"],
                   "pdf-med-B1": ["pdf", "med", "pmc"],
                   "tex-stat-ap-C1": ["latex", "stat-ap", "arxiv"]},
        "given": {"audit": {"G6/ai-phrasing": 4, "G14/abbreviation-unused": 30},
                  "check": {"G7/reference-uncited": 300, "G14/abbreviation-unused": 4,
                            "G6/ai-phrasing": 2},
                  "compare": {"G14/abbreviation-unused": 1}},
        "strata": [
            ["docx-psych-A1", "audit", "G6/ai-phrasing", 4, 1, 1],
            ["docx-psych-A1", "audit", "G14/abbreviation-unused", 10, 4, 1],
            ["docx-med-A2", "audit", "G14/abbreviation-unused", 10, 5, 0],
            ["pdf-med-B1", "audit", "G14/abbreviation-unused", 10, 3, 2],
            ["tex-stat-ap-C1", "check", "G7/reference-uncited", 300, 10, 0],
            ["tex-stat-ap-C1", "check", "G14/abbreviation-unused", 4, 3, 1],
            ["tex-stat-ap-C1", "compare", "G14/abbreviation-unused", 1, 1, 0],
        ],
    },
    "heldout": {
        "run": "main-abcdef012", "commit": "abcdef0123456789abcdef0123456789abcdef01",
        "version": "0.2.502", "milestone": 1,
        "papers": {"h01": "docx", "h02": "pdf"},
        "strata": [["h01", "audit", 3, 2, 1], ["h02", "audit", 5, 1, 4],
                   ["h01", "check", 2, 2, 0]],
    },
}  # fmt: skip


def test_the_made_up_counts_are_counts() -> None:
    page.check(MINI)


# ------------------------------------------------------- counting a made-up mini corpus

SECRET = "Studies show the moon is cheese"
#: A main run's name, its commit's first nine characters after `main-`.
RUN_NAME = "main-012345678"


def warn(code: str, message: str, line: int, **extra) -> dict:
    gate, name = code.split("/")
    return {"gate": gate, "code": name, "message": message, "severity": "warn", "line": line,
            "path": "paper.docx", "context": f"{SECRET}, line {line}", **extra}  # fmt: skip


#: The judged findings, each with its verdict, and what the run gives.
JUDGED = [
    (warn("G14/abbreviation-unused", "'ABC' is defined and never used", 5), "true"),
    (warn("G14/abbreviation-unused", "'DEF' is defined and never used", 9), "false"),
    (warn("G6/vague-attribution", f"'{SECRET}' with no citation nearby", 12), "true"),
]
RUN = [
    warn("G14/abbreviation-unused", "'ABC' is defined and never used", 5),
    warn("G14/abbreviation-unused", "'DEF' is defined and never used", 9),
    warn("G14/abbreviation-unused", "'GHI' is defined and never used", 20),  # no verdict
    # the judged vague attribution, now a question: it accuses nothing
    {**warn("G6/vague-attribution", f"'{SECRET}' with no citation nearby", 12),
     "severity": "info", "question": True},
    # a reading notice, loud: never counted
    {**warn("audit/not-audited", "Limitations, read as the reference list", 30)},
]


def mini_corpus(root: Path, slug: str = "docx-psych-A1") -> Path:
    (root / "report" / "packets").mkdir(parents=True)
    (root / "report" / "judged").mkdir()
    packet = [{"slug": slug, "text": SECRET, "reports": {"audit": {
        "findings": [f for f, _ in JUDGED]}}}]
    verdicts = [{"slug": slug, "report": "audit", "index": i, "verdict": v,
                 "gate": f["gate"], "code": f["code"], "why": SECRET}
                for i, (f, v) in enumerate(JUDGED)]  # fmt: skip
    (root / "report" / "packets" / "psych.json").write_text(json.dumps(packet), "utf-8")
    (root / "report" / "judged" / "psych.json").write_text(json.dumps(verdicts), "utf-8")
    (root / "corpus" / slug).mkdir(parents=True)
    (root / "corpus" / slug / "meta.json").write_text(json.dumps({
        "slug": slug, "format": "docx", "field": "psych", "source": "osf:psyarxiv",
        "main": "paper.docx", "title": SECRET}), "utf-8")
    run = root / "runs" / RUN_NAME
    (run / slug).mkdir(parents=True)
    (run / "run.json").write_text(json.dumps({"commit": "0123456789", "version": "0.2.503",
                                              "sha": "0123456789" * 4}), "utf-8")
    (run / slug / "audit.json").write_text(json.dumps({"findings": RUN}), "utf-8")
    return root


def test_counts_holds_the_judged_warnings_reported_under_their_code(tmp_path: Path) -> None:
    root, out = mini_corpus(tmp_path / "corpus"), tmp_path / "false-alarms.yaml"
    assert tool.main(["--corpus", str(root), "counts", RUN_NAME, "--out", str(out)]) == 0
    written = yaml.safe_load(out.read_text("utf-8"))
    tuning = written["tuning"]
    assert tuning["papers"] == {"docx-psych-A1": ["docx", "psych", "osf:psyarxiv"]}
    # The notice and the question are no warning; the vague attribution, asked now, no row.
    assert tuning["given"] == {"audit": {"G14/abbreviation-unused": 3}}
    assert tuning["strata"] == [["docx-psych-A1", "audit", "G14/abbreviation-unused", 3, 1, 1]]
    assert tuning["verdicts"] == {"first": 3, "batches": 0, "left_out": {}}
    assert (tuning["run"], tuning["version"]) == (RUN_NAME, "0.2.503")
    assert "heldout" not in written
    # Nothing of the paper's text, title, findings or verdicts' reasons is written.
    assert "moon" not in out.read_text("utf-8") and "never used" not in out.read_text("utf-8")


def test_counts_keeps_the_held_out_section_unless_it_is_counted_again(tmp_path: Path) -> None:
    root, out = mini_corpus(tmp_path / "corpus"), tmp_path / "false-alarms.yaml"
    held = mini_corpus(tmp_path / "held", "pdf-med-X9")
    assert tool.main(["--corpus", str(root), "counts", RUN_NAME, "--heldout", str(held),
                      RUN_NAME, "--milestone", "2", "--out", str(out)]) == 0  # fmt: skip
    section = yaml.safe_load(out.read_text("utf-8"))["heldout"]
    # Numbered, by format alone (this one's meta says docx), its row naming no code.
    assert section["papers"] == {"h01": "docx"} and section["milestone"] == 2
    assert section["strata"] == [["h01", "audit", 3, 1, 1]]
    assert "pdf-med-X9" not in out.read_text("utf-8")
    assert tool.main(["--corpus", str(root), "counts", RUN_NAME, "--out", str(out)]) == 0
    assert yaml.safe_load(out.read_text("utf-8"))["heldout"] == section


def test_a_verdict_left_out_is_counted_by_its_reason_and_never_by_its_words(
        tmp_path: Path) -> None:  # fmt: skip
    """A judge's own verdict word, or a verdict with no finding at its place, is left out as
    the corpus tool leaves it out, counted under a fixed name and not refused."""
    root, out = mini_corpus(tmp_path / "corpus"), tmp_path / "false-alarms.yaml"
    path = root / "report" / "judged" / "psych.json"
    odd = {"slug": "docx-psych-A1", "report": "audit", "gate": "G6", "code": "ai-phrasing"}
    path.write_text(json.dumps([*json.loads(path.read_text("utf-8")),
                                {**odd, "index": 0, "verdict": "moon cheese"},
                                {**odd, "index": 99, "verdict": "true"}]), "utf-8")
    assert tool.main(["--corpus", str(root), "counts", RUN_NAME, "--out", str(out)]) == 0
    left = yaml.safe_load(out.read_text("utf-8"))["tuning"]["verdicts"]["left_out"]
    assert left == {"no finding in the packet at its index": 1, "verdict other": 1}
    assert "cheese" not in out.read_text("utf-8")


def test_counts_of_the_held_out_set_need_its_milestone(tmp_path: Path, capsys) -> None:
    root, out = mini_corpus(tmp_path / "corpus"), tmp_path / "false-alarms.yaml"
    assert tool.main(["--corpus", str(root), "counts", RUN_NAME, "--milestone", "1",
                      "--out", str(out)]) == 2  # fmt: skip
    assert "--heldout and --milestone" in capsys.readouterr().err
    assert not out.exists()


def test_the_records_go_where_the_counts_do_and_never_into_the_checkout(
        tmp_path: Path, monkeypatch) -> None:  # fmt: skip
    """Round 1 of #904. The page's own counts, however their path is written, take the
    package's records; any other --out takes records beside it, which the checkout refuses, as
    it does a --records inside it that is not the package's."""
    root = mini_corpus(tmp_path / "corpus")
    page_counts, package = tmp_path / "docs" / "false-alarms.yaml", tmp_path / "package.json"
    page_counts.parent.mkdir()
    monkeypatch.setattr(tool, "COUNTS", page_counts)
    monkeypatch.setattr(tool, "RECORDS", package)
    monkeypatch.chdir(tmp_path)
    tool.counts(root, RUN_NAME, Path("docs") / "false-alarms.yaml")
    assert package.is_file() and not (page_counts.parent / package.name).exists()
    (tmp_path / "elsewhere").mkdir()
    tool.counts(root, RUN_NAME, tmp_path / "elsewhere" / "counts.yaml")
    assert (tmp_path / "elsewhere" / package.name).is_file()
    monkeypatch.setattr(tool, "in_a_checkout", lambda path: "docs" in path.parts)
    with pytest.raises(tool.CorpusError, match="inside the manuscript-guard checkout"):
        tool.counts(root, RUN_NAME, tmp_path / "docs" / "other.yaml")
    with pytest.raises(tool.CorpusError, match="inside the manuscript-guard checkout"):
        tool.counts(root, RUN_NAME, tmp_path / "counts.yaml",
                    records=tmp_path / "docs" / "records.json")  # fmt: skip
    with pytest.raises(tool.CorpusError, match="the same file"):
        tool.counts(root, RUN_NAME, tmp_path / "x.json", records=tmp_path / "x.json")
    # The counts themselves, in a file of the checkout that is not the page's, even where
    # --records is elsewhere: they would stand in the place of the package's records.
    package.write_text("{}", "utf-8")
    monkeypatch.setattr(tool, "in_a_checkout", lambda path: path.name == package.name)
    with pytest.raises(tool.CorpusError, match="docs/false-alarms.yaml alone"):
        tool.counts(root, RUN_NAME, package, records=tmp_path / "elsewhere" / "r.json")
    assert package.read_text("utf-8") == "{}"


def test_counts_that_would_hold_more_than_counts_are_not_written(tmp_path: Path,
                                                                 capsys) -> None:  # fmt: skip
    root, out = mini_corpus(tmp_path / "corpus"), tmp_path / "false-alarms.yaml"
    meta = root / "corpus" / "docx-psych-A1" / "meta.json"
    meta.write_text(json.dumps({**json.loads(meta.read_text("utf-8")),
                                "field": "Psychology of the moon"}), "utf-8")  # fmt: skip
    assert tool.main(["--corpus", str(root), "counts", RUN_NAME, "--out", str(out)]) == 2
    assert "field" in capsys.readouterr().err and not out.exists()


# --------------------------------------------------- the editor's records, from one source

records_path = REPO / "src" / "manuscript_guard" / "data" / "finding_records.json"
KIND_NAMES = frozenset(k.name for k in tool.corpus_counts.editor().KINDS)


def test_the_committed_records_hold_counts_only_and_were_counted_on_the_page_s_run(
        counts: dict) -> None:  # fmt: skip
    document = json.loads(records_path.read_text("utf-8"))
    tool.corpus_counts.check_records(document, KIND_NAMES)
    tuning = counts["tuning"]
    assert document["measured"] == {k: tuning[k] for k in ("run", "commit", "version")}, (
        "the editor's records and the page's counts are of different runs: "
        "run `python tools/corpus.py counts` again")


def test_the_committed_records_agree_with_the_page_s_counts(counts: dict) -> None:
    """A kind of codes nothing parts has the page's own counts of those codes' warnings and
    failures: the same judged findings, in the same papers, and the same share, its codes'
    rows apart as the page's are. One the audit gives as no warning is of its notes, whatever
    the page counts of `check`'s."""
    table = tool.corpus_counts.editor()
    document = json.loads(records_path.read_text("utf-8"))["kinds"]
    measured = page.Counts(counts)
    given = counts["tuning"]["given"]
    in_audit = {code for report in ("audit", "audit-pdf") for code in given.get(report, {})}
    codes_of = {kind.name: {f"{g}/{c}" for g, c in kind.codes} for kind in table.KINDS
                if kind.part not in (table.READ, table.SUMMARY)}
    whole = [name for name, codes in codes_of.items()
             if all(sum(code in other for other in codes_of.values()) == 1 for code in codes)
             and not table.kind_named(name).holds]
    held = 0
    for name in whole:
        rows = measured.rows(lambda r, codes=codes_of[name]: r[2] in codes)
        said = document.get(name)
        if not rows or (not codes_of[name] & in_audit and (
                said is None or said["basis"] == "notes")):
            # Only notes: the page counts warnings and failures, and not `audit`'s.
            assert said is None or said["basis"] == "notes", name
            continue
        share = page.share(rows)
        assert said is not None and said["basis"] == "warnings", name
        assert (said["papers"], said["judged"], said["true"]) == (
            share.papers, share.judged, share.true), name
        assert said["right"] == round(1 - share.share, 4), name
        held += 1
    assert held >= 15
    # Names from the code: `check` warns of them, the audit only asks.
    assert "code-name" in whole and document.get("code-name", {"basis": "notes"})["basis"] == (
        "notes")


def test_the_report_rates_a_kind_from_the_bar_the_page_gives_a_code() -> None:
    table = tool.corpus_counts.editor()
    assert (table.SHOWN_FROM, table.SHOWN_PAPERS) == (page.LEAST_JUDGED, page.LEAST_PAPERS)


def test_counts_writes_the_editor_s_records_of_the_same_run(tmp_path: Path) -> None:
    root, out = mini_corpus(tmp_path / "corpus"), tmp_path / "false-alarms.yaml"
    assert tool.main(["--corpus", str(root), "counts", RUN_NAME, "--out", str(out)]) == 0
    text = out.with_name(records_path.name).read_text("utf-8")
    document = json.loads(text)
    assert document["measured"] == {"run": RUN_NAME, "commit": "0123456789" * 4,
                                    "version": "0.2.503"}  # fmt: skip
    # The warnings of the unused abbreviation, two of three judged and one of them false; the
    # vague attribution judged, which the run now asks, among the notes.
    assert document["kinds"] == {
        "vague-attribution": {"basis": "notes", "papers": 1, "judged": 1, "true": 1,
                              "right": 1.0},
        "abbreviation-unused": {"basis": "warnings", "papers": 1, "judged": 2, "true": 1,
                                "right": 0.5},
    }
    assert "moon" not in text and "never used" not in text


class MadeUp:
    """A run of made-up findings, as `corpus_counts.editor_records` reads one."""

    def __init__(self, said: dict[tuple[str, str], list[dict]]) -> None:
        self.said = said

    def all_reports(self):
        for (slug, report), found in sorted(self.said.items()):
            yield slug, report, found

    def findings(self, slug: str, report: str) -> list[dict] | None:
        return self.said.get((slug, report))


def judged_at(slug: str, code: str, verdict: str, used: list[int], state: str = "asked",
              report: str = "audit", notice: bool = False) -> dict:
    return {"slug": slug, "report": report, "code": code, "verdict": verdict, "state": state,
            "used": used, "notice": notice}  # fmt: skip


def note(code: str, **extra) -> dict:
    return {**warn(code, "said", 1), "severity": "info", **extra}


def test_a_note_that_lists_forms_counts_each_of_them() -> None:
    """Four forms in the first paper, one of two judged false: half of the four, and the one
    of the second, right: 2 false of 5."""
    forms = [{"form": form} for form in ("AB", "CD", "EF", "GH")]
    said = note("G14/abbreviation-undefined", question=True, forms=forms)
    one = note("G14/abbreviation-undefined", question=True, forms=forms[:1])
    run = MadeUp({("a", "audit"): [said], ("b", "audit"): [one]})
    rows = [judged_at("a", "G14/abbreviation-undefined", "true", [0]),
            judged_at("a", "G14/abbreviation-undefined", "false", [0]),
            judged_at("b", "G14/abbreviation-undefined", "true", [0])]  # fmt: skip
    records, left = tool.corpus_counts.editor_records(run, rows)
    assert left == 0
    assert records["abbreviation-undefined"] == {
        "basis": "notes", "papers": 2, "judged": 3, "true": 2, "right": 0.6}


def test_a_judged_finding_counts_under_its_own_code_only() -> None:
    """One asked by a finding of another code at its place says nothing of that code: an
    unused short form that a question on undefined ones lists is no verdict on it."""
    run = MadeUp({("a", "audit"): [note("G14/abbreviation-undefined", question=True)]})
    rows = [judged_at("a", "G14/abbreviation-unused", "true", [0])]
    assert tool.corpus_counts.editor_records(run, rows) == ({}, 0)


def test_a_code_the_report_parts_is_counted_in_each_of_its_kinds() -> None:
    """A bare placeholder ("XXXX") and text left for the writer ("TODO") are one code of G6 and
    two kinds: each judged finding is one of them, by its rule."""
    bare = note("G6/model-artefact", key="G6|model-artefact|placeholder-word: xxxx|d1")
    left_in = note("G6/model-artefact", key="G6|model-artefact|placeholder-word: todo|d2")
    run = MadeUp({("a", "audit"): [bare, left_in]})
    rows = [judged_at("a", "G6/model-artefact", "true", [0]),
            judged_at("a", "G6/model-artefact", "false", [1])]  # fmt: skip
    records, left = tool.corpus_counts.editor_records(run, rows)
    assert left == 0
    assert (records["placeholder"]["true"], records["placeholder"]["judged"]) == (1, 1)
    assert (records["left-in"]["true"], records["left-in"]["judged"]) == (0, 1)
    # One matched to findings of both kinds is of neither, and said to be left out.
    both = judged_at("a", "G6/model-artefact", "true", [0, 1])
    assert tool.corpus_counts.editor_records(run, [both]) == ({}, 1)


def test_a_question_on_an_unused_short_form_is_no_warning_of_it() -> None:
    """#877's question has a kind of its own, so a judged warning of the code does not rate
    it and a judged question does not rate the warning."""
    run = MadeUp({("a", "audit"): [note("G14/abbreviation-unused", question=True),
                                    warn("G14/abbreviation-unused", "x", 3)]})  # fmt: skip
    rows = [judged_at("a", "G14/abbreviation-unused", "true", [0]),
            judged_at("a", "G14/abbreviation-unused", "false", [1], "reported")]  # fmt: skip
    records, _left = tool.corpus_counts.editor_records(run, rows)
    assert (records["abbreviation-name"]["basis"], records["abbreviation-name"]["true"]) == (
        "notes", 1)
    assert (records["abbreviation-unused"]["basis"],
            records["abbreviation-unused"]["true"]) == ("warnings", 0)


def test_what_a_word_file_holds_has_no_record_of_its_own() -> None:
    """`document-holds` is text no reader sees, or a tracked change, by what the file holds,
    which a run's finding does not say: no kind of it has a record."""
    run = MadeUp({("a", "audit"): [warn("audit/document-holds", "x", 3)]})
    rows = [judged_at("a", "audit/document-holds", "true", [0], "reported")]
    assert tool.corpus_counts.editor_records(run, rows) == ({}, 0)


def test_a_question_given_as_a_warning_is_counted_with_the_notes() -> None:
    """A question accuses nothing, however loud: it is neither the kind's warnings nor, in the
    run, more judged than it gave."""
    asked = {**warn("G14/abbreviation-unused", "x", 3), "question": True}
    run = MadeUp({("a", "audit"): [asked]})
    rows = [judged_at("a", "G14/abbreviation-unused", "true", [0])]
    records, _left = tool.corpus_counts.editor_records(run, rows)
    assert records == {"abbreviation-name": {
        "basis": "notes", "papers": 1, "judged": 1, "true": 1, "right": 1.0}}


def test_what_the_check_read_and_a_reading_notice_have_no_record() -> None:
    run = MadeUp({("a", "audit"): [note("audit/not-audited"), note("audit/over-header-n"),
                                    warn("G7/reference-uncited", "x", 3)]})  # fmt: skip
    rows = [judged_at("a", "audit/not-audited", "true", [0], notice=True),
            judged_at("a", "audit/over-header-n", "true", [1]),
            judged_at("a", "G7/reference-uncited", "true", [2], "reported")]  # fmt: skip
    assert tool.corpus_counts.editor_records(run, rows) == ({}, 0)


def test_a_kind_the_audit_only_asks_is_counted_in_its_notes_though_check_warns_of_it() -> None:
    """Round 1 of #904: `check` warns of a name from the code, judged right every time, and the
    audit, which gives it as a note because it was wrong in most, is judged wrong in both. The
    report says it under the note, so its record is the note's."""
    run = MadeUp({("a", "check"): [warn("G14/code-name-in-prose", "x", 3)],
                  ("a", "audit"): [note("G14/code-name-in-prose"),
                                   note("G14/code-name-in-prose")]})  # fmt: skip
    rows = [judged_at("a", "G14/code-name-in-prose", "true", [0], "reported", "check"),
            judged_at("a", "G14/code-name-in-prose", "false", [0]),
            judged_at("a", "G14/code-name-in-prose", "false", [1])]  # fmt: skip
    records, _left = tool.corpus_counts.editor_records(run, rows)
    assert records["code-name"] == {
        "basis": "notes", "papers": 1, "judged": 2, "true": 0, "right": 0.0}


def test_a_warning_the_audit_gives_of_a_pdf_alone_is_the_audit_s() -> None:
    """The audit of a paper's PDF is the audit: a kind it warns of there is counted in its
    warnings, though a Word paper's audit only notes it."""
    run = MadeUp({("a", "audit"): [note("G14/abbreviation-unused")],
                  ("b", "audit-pdf"): [warn("G14/abbreviation-unused", "x", 3)]})  # fmt: skip
    rows = [judged_at("a", "G14/abbreviation-unused", "false", [0]),
            judged_at("b", "G14/abbreviation-unused", "true", [0], "reported",
                      "audit-pdf")]  # fmt: skip
    records, _left = tool.corpus_counts.editor_records(run, rows)
    assert records["abbreviation-unused"] == {
        "basis": "warnings", "papers": 1, "judged": 1, "true": 1, "right": 1.0}


def test_a_kind_the_run_s_audits_give_in_no_form_is_rated_by_what_was_judged() -> None:
    """Round 2 of #904. `compare` or `check` alone gave it: its warnings where any was judged,
    else its notes."""
    run = MadeUp({("a", "compare"): [warn("G14/notation-interval", "x", 3)],
                  ("b", "check"): [note("G2/display-not-cited")]})  # fmt: skip
    rows = [judged_at("a", "G14/notation-interval", "true", [0], "reported", "compare"),
            judged_at("b", "G2/display-not-cited", "true", [0], "asked", "check")]  # fmt: skip
    records, _left = tool.corpus_counts.editor_records(run, rows)
    assert records["interval-form"] == {
        "basis": "warnings", "papers": 1, "judged": 1, "true": 1, "right": 1.0}
    assert records["display-order"] == {
        "basis": "notes", "papers": 1, "judged": 1, "true": 1, "right": 1.0}


def test_a_kind_the_audit_warns_of_has_no_record_from_notes_alone() -> None:
    """The basis is what the audit gives, not what was judged: three warnings with no verdict
    and one judged note are no record of the notes."""
    run = MadeUp({("a", "audit"): [*(warn("G14/abbreviation-unused", "x", n) for n in (3, 4, 5)),
                                    note("G14/abbreviation-unused")]})  # fmt: skip
    rows = [judged_at("a", "G14/abbreviation-unused", "false", [3])]
    assert tool.corpus_counts.editor_records(run, rows) == ({}, 0)


def test_a_kind_of_several_codes_is_weighted_code_by_code_as_the_page_is() -> None:
    """Verdicts were capped at ten a code a report: a hundred warnings of one code, ten judged
    and all false, and one of another, judged right. The page counts them apart; pooled, the
    one would weigh as the ten."""
    run = MadeUp({("a", "audit"): [*(warn("G7/citation-beyond-list", "x", n) for n in range(100)),
                                    warn("G7/citation-not-listed", "y", 200)]})  # fmt: skip
    rows = [*(judged_at("a", "G7/citation-beyond-list", "false", [n], "reported")
              for n in range(10)),
            judged_at("a", "G7/citation-not-listed", "true", [100], "reported")]  # fmt: skip
    (record,) = tool.corpus_counts.editor_records(run, rows)[0].values()
    by_page = page.share([("a", 100, 0, 10), ("a", 1, 1, 0)])
    assert record["right"] == round(1 - by_page.share, 4) and record["right"] < 0.02


def test_more_judged_notes_than_the_run_lists_weigh_as_many_and_stop_nothing() -> None:
    """A list with one form, judged once by its form's key and once as a whole: two judged of
    one. The false-alarm page counts none of it, so nothing here may keep it from being
    written."""
    said = note("G14/abbreviation-undefined", question=True, forms=[{"form": "AB"}])
    run = MadeUp({("a", "audit"): [said]})
    rows = [judged_at("a", "G14/abbreviation-undefined", "true", [0]),
            judged_at("a", "G14/abbreviation-undefined", "false", [0])]  # fmt: skip
    records, _left = tool.corpus_counts.editor_records(run, rows)
    assert records["abbreviation-undefined"] == {
        "basis": "notes", "papers": 1, "judged": 2, "true": 1, "right": 0.5}


def test_a_kind_of_notes_alone_is_counted_in_its_notes_and_a_kind_of_warnings_in_those() -> None:
    """A kind the audit warns of is counted in its warnings, as the page counts the code, its
    notes left out; a kind it only asks, in its notes."""
    run = MadeUp({("a", "audit"): [warn("G14/abbreviation-used-before-defined", "x", 3),
                                    note("G14/abbreviation-used-before-defined"),
                                    note("audit/abstract-not-found")]})  # fmt: skip
    rows = [judged_at("a", "G14/abbreviation-used-before-defined", "true", [0], "reported"),
            judged_at("a", "G14/abbreviation-used-before-defined", "false", [1]),
            judged_at("a", "audit/abstract-not-found", "false", [2])]  # fmt: skip
    records, _left = tool.corpus_counts.editor_records(run, rows)
    assert records["abbreviation-early"] == {
        "basis": "warnings", "papers": 1, "judged": 1, "true": 1, "right": 1.0}
    assert records["abstract-not-found"] == {
        "basis": "notes", "papers": 1, "judged": 1, "true": 0, "right": 0.0}


def test_more_judged_than_the_run_gave_is_refused() -> None:
    """Of warnings, as the page's own rows are refused: a warning in the run's list is one."""
    run = MadeUp({("a", "audit"): [warn("G14/abbreviation-unused", "x", 3)]})
    rows = [judged_at("a", "G14/abbreviation-unused", "true", [0], "reported"),
            judged_at("a", "G14/abbreviation-unused", "false", [0], "reported")]  # fmt: skip
    with pytest.raises(tool.CorpusError, match="more than the 1"):
        tool.corpus_counts.editor_records(run, rows)


@pytest.mark.parametrize("how", ["a message in a kind", "a kind of its own", "a name beside",
                                 "right past one", "more right than judged",
                                 "a run in words", "another key"])  # fmt: skip
def test_records_that_hold_more_than_counts_are_refused(how: str) -> None:
    document = {"measured": {"run": RUN_NAME, "commit": "0123456789" * 4, "version": "0.2.503"},
                "kinds": {"never-cited": {"basis": "warnings", "papers": 4, "judged": 17,
                                          "true": 15, "right": 0.88}}}  # fmt: skip
    tool.corpus_counts.check_records(document, KIND_NAMES)
    said = document["kinds"]["never-cited"]
    if how == "a message in a kind":
        said["message"] = SECRET
    elif how == "a kind of its own":
        document["kinds"]["studies show"] = dict(said)
    elif how == "a name beside":
        said["papers"] = "The moon"
    elif how == "right past one":
        said["right"] = 1.5
    elif how == "more right than judged":
        said["true"] = 18
    elif how == "a run in words":
        document["measured"]["run"] = "the-moon-is-cheese"
    else:
        document["sentence"] = SECRET
    with pytest.raises(tool.CorpusError):
        tool.corpus_counts.check_records(document, KIND_NAMES)
