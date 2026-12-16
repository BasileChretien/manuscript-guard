"""G4's notes on what an audited paper's statements say, whatever the journal
(`auditing.statements`)."""

from __future__ import annotations

import bisect
import json
import re
from pathlib import Path

import pytest

from manuscript_guard.auditing.statements import (
    PLACEHOLDER,
    PROMISED,
    TWICE,
    notes,
    statements_in,
)

RUN_IN = """# Methods

We read 412 counts.

# Declarations

Author contributions. AB drew the kites and CD timed the flights. Funding. The Kite Trust paid
for the work. Competing interests. AB is paid by a kite maker that had no part in this work.
The disclosures of two co-authors are still pending. Data availability. The flight logs and the wind
tables will be deposited in Figshare. Ethics approval and consent to participate. No approval
was needed for flying kites. Consent for publication. Not needed.

# Data availability

The flight logs and the wind tables will be deposited in Figshare.

# References
"""


def _place(text: str):
    starts = [0, *(index + 1 for index, char in enumerate(text) if char == "\n")]

    def place(offset: int):
        line = bisect.bisect_right(starts, offset)
        return None, line, f"manuscript/main.md:{line}"

    return place


def _noted(text: str) -> list[tuple[str, int | None]]:
    return [(finding.code, finding.line) for finding in notes(text, _place(text))]


def test_a_run_in_declarations_paragraph_is_read_as_its_statements() -> None:
    read = [(each.kind, " ".join(each.text.split())) for each in statements_in(RUN_IN)]
    assert read == [
        ("contributions", "AB drew the kites and CD timed the flights."),
        ("funding", "The Kite Trust paid for the work."),
        ("interests", "AB is paid by a kite maker that had no part in this work. "
                      "The disclosures of two co-authors are still pending."),
        ("data", "The flight logs and the wind tables will be deposited in Figshare."),
        ("ethics", "No approval was needed for flying kites."),
        ("data", "The flight logs and the wind tables will be deposited in Figshare."),
    ]


def test_the_three_notes_are_said_where_they_stand() -> None:
    found = notes(RUN_IN, _place(RUN_IN))
    assert [(f.code, f.line) for f in found] == [(PLACEHOLDER, 9), (PROMISED, 9), (TWICE, 13)]
    assert "'The disclosures of two co-authors are still pending.'" in found[0].message
    assert found[0].message.startswith("the competing interests statement says part of it")
    assert found[2].message.endswith("the first is at manuscript/main.md:9")
    assert all(f.gate == "G4" and f.severity == "info" for f in found)


def test_a_sentence_that_is_only_a_statement_s_name_is_no_label_outside_declarations() -> None:
    text = ("# Discussion\n\nFunding. The study is pending. Data availability. The logs "
            "will be deposited on Zenodo.\n")
    assert statements_in(text) == []
    assert _noted(text) == []


@pytest.mark.parametrize("said", [
    "The disclosures of two co-authors are pending.",
    "The approval number is still pending.",
    "The details of the second grant remain pending.",
    "The grant numbers are to be added.",
    "The committee's reference is to be confirmed.",
    "Placeholder for the funders.",
])  # fmt: skip
def test_a_sentence_saying_its_statement_is_still_to_come_is_noted(said: str) -> None:
    text = f"# Funding\n\nThe Kite Trust paid for the work. {said}\n"
    assert _noted(text) == [(PLACEHOLDER, 3)]


@pytest.mark.parametrize("said", [
    "AB holds a patent pending on the method.",
    "AB has applied for a patent (pending).",
    "The authors declare no competing interests.",
    "AB is an inventor on a patent application that is pending.",
    "CD has a grant application that is currently pending with the agency.",
    "The second grant remains pending.",
])  # fmt: skip
def test_a_disclosure_that_names_something_pending_is_no_placeholder(said: str) -> None:
    assert _noted(f"# Competing interests\n\n{said}\n") == []


def test_a_statement_that_says_only_that_it_is_to_come_is_noted_once() -> None:
    found = notes("**Funding:** To be added.\n", _place("**Funding:** To be added.\n"))
    assert [(f.code, f.line) for f in found] == [(PLACEHOLDER, 1)]
    assert "says only that it is still to come: 'To be added.'" in found[0].message


@pytest.mark.parametrize("said", [
    "The flight logs and the tables will be archived in Zenodo.",
    "The scripts will be deposited in Dryad.",
    "The data will also be uploaded to Figshare.",
    "The code will be made publicly available on GitHub.",
    "We will make the tables openly available in the OSF.",
    "The tables are to be deposited upon acceptance.",
    "The code is released on publication of the paper.",
])  # fmt: skip
def test_a_data_statement_promising_a_deposit_and_naming_nothing_is_noted(said: str) -> None:
    assert _noted(f"# Data availability\n\n{said}\n") == [(PROMISED, 3)]


@pytest.mark.parametrize("said", [
    "The flight logs will be archived in Zenodo (https://doi.org/10.5281/zenodo.1234567).",
    "The data will be made available on reasonable request to the corresponding author.",
    "The data are deposited in Dryad.",
    "The sequences will be deposited in GEO under GSE123456.",
    "Data on publication counts were obtained from Scopus.",
    "Data on acceptance rates came from the journals.",
    "Deidentified data will be available after publication to investigators whose proposal is "
    "approved.",
])  # fmt: skip
def test_a_data_statement_with_an_identifier_or_on_request_is_not_noted(said: str) -> None:
    assert _noted(f"# Data availability\n\n{said}\n") == []


def test_a_promise_to_share_is_not_read_as_a_deposit() -> None:
    """Known gaps: "shared" is no deposit verb (Basile, 2026-12-16), put off to acceptance or
    not (round 1 of #1120)."""
    assert _noted("# Data availability\n\nThe code will be shared on GitHub.\n") == []
    assert _noted("# Data availability\n\nThe data will be shared upon acceptance.\n") == []


def test_a_promise_of_a_deposit_in_another_statement_is_not_noted() -> None:
    assert _noted("# Funding\n\nThe report will be published by the funder.\n") == []


def test_a_label_and_a_heading_of_the_same_words_are_printed_twice() -> None:
    text = ("Funding: The Kite Trust funded the work.\n\n# Results\n\nWe counted.\n\n"
            "# Funding\n\nThe kite trust funded the work\n")
    assert _noted(text) == [(TWICE, 7)]


def test_two_statements_of_a_kind_in_other_words_are_not_printed_twice() -> None:
    text = ("Funding: The Kite Trust funded the work.\n\n# Funding\n\nThe Kite Trust funded the "
            "work (grant KT-12).\n")
    assert _noted(text) == []


@pytest.mark.parametrize("text", [
    "# Funding\n\nNot applicable.\n\n# Acknowledgements\n\nNot applicable.\n",
    "Disclosures: None.\n\nConflicts of interest: None.\n",
    "# Declarations\n\nFunding. Not applicable. Acknowledgements. Not applicable.\n",
])  # fmt: skip
def test_two_statements_of_a_kind_under_other_names_are_not_printed_twice(text: str) -> None:
    """G4 reads Funding and Acknowledgements as one kind, and Disclosures and Conflicts of
    interest as another, so the same "Not applicable." under each was one statement printed
    twice (round 1 of #1120). A copy has its statement's name too (Basile, 2026-12-17, "Same
    name too")."""
    assert _noted(text) == []


def test_a_label_inside_a_heading_of_its_kind_is_read_once() -> None:
    text = "# Funding\n\nFunding: The Kite Trust funded the work.\n"
    assert [each.kind for each in statements_in(text)] == ["funding"]
    assert _noted(text) == []


def test_the_audit_lists_the_notes_apart_and_strict_does_not_count_them(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from manuscript_guard.cli import main

    paper = tmp_path / "paper.md"
    paper.write_text(RUN_IN, encoding="utf-8", newline="\n")
    assert main(["audit", str(paper), "--strict"]) == 0
    out = capsys.readouterr().out
    assert "=== Statements (G4) (not counted by --strict) ===" in out
    assert re.search(r"(?m)^  Statements +3 notes, not counted by --strict; see its section "
                     r"below$", out)
    assert "the data availability statement is printed twice" in out
    assert "the first is at paper.md:9" in out
    main(["audit", str(paper), "--json"])
    said = json.loads(capsys.readouterr().out)
    noted = [(item["code"], item["counted"]) for item in said["findings"]
             if item["section"] == "Statements (G4)"]  # fmt: skip
    assert noted == [(PLACEHOLDER, False), (PROMISED, False), (TWICE, False)]


def test_a_placeholder_or_a_list_after_a_run_in_name_is_no_name_of_its_own() -> None:
    """"Placeholder for the funders." would end the statement as a name of no kind, and "AE:
    Conceptualization, Funding acquisition." open a funding statement, as PLOS writes the
    contributions: neither is a name."""
    text = ("# Declarations\n\nAuthor contributions. AE: Conceptualization, Funding "
            "acquisition. BS: Supervision. Funding. The Kite Trust paid for the work. "
            "Placeholder for the funders.\n")
    read = [(each.kind, " ".join(each.text.split())) for each in statements_in(text)]
    assert read == [
        ("contributions", "AE: Conceptualization, Funding acquisition. BS: Supervision."),
        ("funding", "The Kite Trust paid for the work. Placeholder for the funders."),
    ]
    assert _noted(text) == [(PLACEHOLDER, 3)]
