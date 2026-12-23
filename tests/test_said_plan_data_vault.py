"""What is said of the data held in the vault keeps its pattern and its values (`said`), and no
value holds what the printed sentence leaves out: a digest, the time of a release, the count
that is below the minimum, what a file that does not read says. A value kept apart is one more
place each could show, in `--json` and in whatever a front end makes of it."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from said_again import leaves, sentence, told

from manuscript_guard.contracts.results import Fragment, Results
from manuscript_guard.digests import sha256_of
from manuscript_guard.findings import Finding
from manuscript_guard.gates.vault import _HINT, check_vault_results
from manuscript_guard.said import Said
from manuscript_guard.vault import REGISTRY, RELEASES
from manuscript_guard.vault.records import read_releases
from manuscript_guard.vault.release import Outbox, small_signable

RUN = "20260101-000000"
#: What a sentence never says: the digest registered, the one read and the one released, of
#: each its first characters as the whole; the rest of a release's time; who released it.
REGISTERED, READ, RELEASED = "1a" * 32, "2b" * 32, "3c" * 32
TIME = "T03:04:05.678901+00:00"
WITHHELD = (REGISTERED[:6], READ[:6], RELEASED[:6], "03:04", "678901", "Jane Doe")


def _values(said: str) -> list[object]:
    """Every object a sentence keeps, at whatever depth, as it is and not as it is shown."""
    if isinstance(said, Said):
        return [one for value in said.values.values() for one in _values(value)]
    if isinstance(said, (list, tuple)):
        return [one for value in said for one in _values(value)]
    return [said]


def shows_no_more_than_it_prints(finding: Finding, *withheld: str) -> None:
    """Each value of the finding is in the sentence printed; and what is withheld is in none
    of what `--json` gives, nor in an object a sentence keeps, an error for one."""
    for said in (finding.message, finding.hint):
        if not isinstance(said, Said) or not said.values:
            continue
        for shown in leaves(told(said)):
            assert shown in str(said), (shown, said)
        for kept in _values(said):
            assert isinstance(kept, (str, int, Path)) or kept is REGISTRY, type(kept)
    given = json.dumps(finding.as_dict(), ensure_ascii=False)
    for one in withheld:
        assert one not in given, (one, given)


@pytest.fixture
def paper(tmp_path: Path) -> SimpleNamespace:
    """A project with a results file, a registry of one label and a folder for releases."""
    for folder in ("results", "design", RELEASES):
        (tmp_path / folder).mkdir(parents=True)
    (tmp_path / "results" / "model.json").write_text("{}", encoding="utf-8")
    (tmp_path / REGISTRY).write_text(
        "schema: manuscript-guard/vault/1\nfiles:\n"
        f"  - {{label: cohort.csv, sha256: {REGISTERED}}}\n", encoding="utf-8")  # fmt: skip
    return SimpleNamespace(root=tmp_path, paper={"custodian": {"minimum_cell_count": 5}})


def _release(paper: SimpleNamespace, digest: str, run: str = RUN) -> None:
    document = {
        "schema": "manuscript-guard/vault-release/1", "run": run, "released_by": "Jane Doe",
        "released_at": f"2026-01-02{TIME}", "ran_at": f"2026-01-01{TIME}", "scripts": [],
        "ran": [], "inputs": [], "warnings": [],
        "files": [{"path": "results/model.json", "sha256": digest, "bytes": 2,
                   "kind": "results"}],
    }  # fmt: skip
    (paper.root / RELEASES / f"{RUN}.json").write_text(json.dumps(document), encoding="utf-8")


def _said(paper: SimpleNamespace, label: str = "cohort.csv", digest: str = READ,
          vault: dict | None = None) -> dict[str, Finding]:  # fmt: skip
    fragment = Fragment(paper.root / "results" / "model.json", "analysis/a.py", "2026-01-01",
                        ({"path": f"vault:{label}", "sha256": digest},), {}, {},
                        vault=vault)  # fmt: skip
    report = check_vault_results(paper, Results({}, (fragment,)), "drafting")
    return {finding.code: finding for finding in report.findings}


def test_results_of_other_data_say_the_label_and_neither_digest(paper) -> None:
    finding = _said(paper)["vault-input-changed"]
    assert finding.message == (
        "model.json read vault:cohort.csv with a digest other than the one design/vault.yaml "
        "registers: these results are from other data than those registered")  # fmt: skip
    assert told(finding.message)["values"] == {
        "file": "model.json", "label": "cohort.csv", "registry": "design/vault.yaml"}  # fmt: skip
    assert told(finding.hint)["values"] == {"hint": sentence(str(_HINT))}
    assert finding.context == "written 2026-01-01 by analysis/a.py"
    shows_no_more_than_it_prints(finding, *WITHHELD)


def test_a_label_the_registry_does_not_hold_says_no_label_it_does(paper) -> None:
    finding = _said(paper, label="other.csv")["vault-input-unregistered"]
    assert finding.message == (
        "model.json read vault:other.csv, which design/vault.yaml does not register")  # fmt: skip
    assert told(finding.message)["values"] == {
        "file": "model.json", "label": "other.csv", "registry": "design/vault.yaml"}  # fmt: skip
    assert told(finding.hint)["values"] == {"registry": "design/vault.yaml"}
    assert finding.context is None
    shows_no_more_than_it_prints(finding, *WITHHELD, "cohort.csv")


def test_a_file_changed_since_its_release_says_the_day_and_not_the_time(paper) -> None:
    _release(paper, RELEASED)
    finding = _said(paper, digest=REGISTERED)["vault-result-unreleased"]
    assert finding.message == (
        "model.json holds results from the data held in the vault, and it is not the file "
        f"released on 2026-01-02 (run {RUN}): changed since")  # fmt: skip
    why = told(finding.message)["values"]["why"]
    assert why["values"] == {"day": "2026-01-02", "run": RUN}
    assert (finding.hint, finding.context) == (_HINT, None)
    shows_no_more_than_it_prints(finding, *WITHHELD, sha256_of(finding.path)[:6])


@pytest.mark.parametrize(("vault", "why"), [
    (None, "no person has released it: copied from the vault's outbox by hand, or written by a "
     "run outside `vault run`"),
    ({"released": True, "run": "20260109-000000", "by": "Jane Doe"},
     "it says it was released, and no record of a release holds it"),
])  # fmt: skip
def test_a_file_no_release_holds_says_why_in_words_alone(paper, vault, why) -> None:
    finding = _said(paper, digest=REGISTERED, vault=vault)["vault-result-unreleased"]
    assert told(finding.message)["values"] == {"file": "model.json", "why": sentence(why)}
    assert (finding.hint, finding.context) == (_HINT, None)
    shows_no_more_than_it_prints(finding, *WITHHELD, "20260109")


@pytest.mark.parametrize("text", [
    '{"patient": "Jane Doe", "count": 3', '{"patient": "Jane Doe"} 3', "Jane Doe",
])  # fmt: skip
def test_a_record_that_does_not_read_gives_none_of_what_it_holds(paper, text: str) -> None:
    """The error holds the whole of what it was reading, in its `doc`: what is kept is what it
    says, where it stopped."""
    (paper.root / RELEASES / f"{RUN}.json").write_text(text, encoding="utf-8")
    _records, (finding,) = read_releases(paper.root)
    assert finding.message.startswith(f"{RUN}.json: not a record of a release it can read (")
    assert set(told(finding.message)["values"]) == {"file", "problem"}
    assert (finding.hint, finding.context) == (None, None)
    shows_no_more_than_it_prints(finding, "Jane Doe", "patient")


def test_a_record_of_another_run_names_the_two_files_and_nothing_of_the_release(paper) -> None:
    _release(paper, RELEASED, run="20260102-000000")
    _records, (finding,) = read_releases(paper.root)
    assert finding.message == (
        f"{RUN}.json records the release of run 20260102-000000, whose record is "
        "20260102-000000.json")  # fmt: skip
    assert told(finding.message)["values"] == {"file": f"{RUN}.json", "run": "20260102-000000"}
    assert (finding.hint, finding.context) == (None, None)
    shows_no_more_than_it_prints(finding, *WITHHELD)


def test_a_small_count_is_said_by_its_file_and_the_minimum_and_never_given(paper) -> None:
    box = Outbox("r1", paper.root, {}, fragments=["results/model.json"])
    small = [SimpleNamespace(fragment="results/model.json", key="deaths.men", count=count,
                             value=count, display=str(count)) for count in (3, 4)]  # fmt: skip
    signable = small_signable(paper, box, small)
    (finding,) = signable.findings
    assert finding.message == (
        "results/model.json holds a count below the data custodian's minimum of 5, and the "
        "release puts the file in the project whole")  # fmt: skip
    assert told(finding.message)["values"] == {"file": "results/model.json", "minimum": 5}
    # Each word of the finding's is written here, so that no count is said beside the sentence.
    assert finding.hint == (
        "hold it back in the analysis, as fewer than the minimum or merged with another "
        "category, and run it again")  # fmt: skip
    assert finding.context is None
    shows_no_more_than_it_prints(finding, "deaths.men", signable.digest[:6])
