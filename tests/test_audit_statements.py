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
    "The grant numbers are to be added.",
    "The committee's reference is to be confirmed.",
    "Placeholder for the funders.",
    "Funding information for CD and EF is pending.",
    # The statement's own word opens the sentence, whatever stands before "is pending"
    # (round 3 of #1120; Basile, 2026-12-17, "Strict exact forms").
    "The disclosures of AB, CD and EF are still pending.",
    "Funding details (grant numbers) are pending.",
    "The disclosure reports are pending.",
    # The whole sentence is one of a closed list of forms, from its first word to its stop
    # (round 4 of #1120): a possessive, a kind's word, names after "of", "for" or "from".
    "CD's disclosure is still pending.",
    "The authors' disclosures are pending.",
    "The competing interest disclosures of CD are pending.",
    "Disclosures from the other authors are pending.",
    "The details of AB and CD remain pending.",
    "To follow.",
    "Details to follow.",
    "Funding details to follow.",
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
    # The statement's own matter elsewhere in the sentence (round 2 of #1120).
    "AB has received funding from Pfizer and is an inventor on a patent application that is "
    "pending.",
    "As listed in the ICMJE disclosure form, CD has a grant application that is pending.",
    # A sentence that does not open on the statement's own word (round 3 of #1120).
    "Our application for funding is pending.",
    "CD holds funding from the Kite Trust for a grant application that is pending.",
    # The statement's own word, then a clause of something else pending (round 4 of #1120).
    "Funding for AB's travel was received from Pfizer, and AB holds a patent application "
    "that is pending.",
    "AB's patent application is pending.",
    "The grant application of CD is pending.",
    # A possessive before something other than a disclosure (round 5 of #1120).
    "AB's funding is pending.", "Pfizer's funding is pending.",
])  # fmt: skip
def test_a_disclosure_that_names_something_pending_is_no_placeholder(said: str) -> None:
    assert _noted(f"# Competing interests\n\n{said}\n") == []


def test_a_sentence_that_ends_in_to_follow_is_no_placeholder() -> None:
    """Round 4 of #1120: "to follow" is a placeholder only as a whole sentence."""
    text = ("# Ethics\n\nThe study adhered to the Declaration of Helsinki, which all "
            "investigators agreed to follow.\n")
    assert _noted(text) == []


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
    # Made available or shared, put off to acceptance or publication (round 2 of #1120).
    "The data will be made available on acceptance.",
    "Data will be made available in a public repository upon publication.",
    "The data will be shared upon acceptance.",
    # A proposal named that is no offer to those whose proposal is approved (round 3).
    "The data will be deposited in Dryad upon publication, as proposed in the protocol.",
    "Data will be archived on OSF upon acceptance of this proposal.",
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
    # Acceptance and publication as a noun's (round 2 of #1120).
    "Data on publication counts are publicly available from PubMed.",
    "Data on acceptance rates were released by the journals.",
    # Acceptance or publication in a noun, or no future (round 3 of #1120).
    "Data on publication and citation counts were obtained from Scopus.",
    "Data on the acceptance of vaccines were obtained from the national survey.",
    "Data on publication in high-impact journals were extracted from Web of Science.",
    "The logs were deposited upon publication of the protocol.",
    "Data will be shared after publication with investigators approved by the steering "
    "committee.",
])  # fmt: skip
def test_a_data_statement_with_an_identifier_or_on_request_is_not_noted(said: str) -> None:
    assert _noted(f"# Data availability\n\n{said}\n") == []


def test_a_promise_to_share_is_not_read_as_a_deposit() -> None:
    """Known gaps: "shared" is no deposit verb (Basile, 2026-12-16), unless the sharing is put
    off to acceptance or publication (round 2 of #1120)."""
    assert _noted("# Data availability\n\nThe code will be shared on GitHub.\n") == []


@pytest.mark.parametrize("text", [
    "# Competing interests\n\nAB's patent application is pending, and the disclosures of CD "
    "are pending.\n",
    "# Data availability\n\nThe code is released on publication of the paper.\n",
    "# Data availability\n\nWe will make the data available upon publication.\n",
    "# Data availability\n\nData will be made available upon publication in Dryad.\n",
    "# Data availability\n\nUpon publication, the data will be shared.\n",
    # A pending note inside a longer sentence, or a subject outside the forms (round 4).
    "# Funding\n\nFunding information has been requested and is pending.\n",
    "# Funding\n\nThe details of the second grant remain pending.\n",
    "# Funding\n\nDetails of the second grant to follow.\n",
    # A clause that goes on after acceptance or publication (round 4 of #1120).
    "# Data availability\n\nThe data will be made available upon acceptance of the "
    "manuscript for publication.\n",
    "# Data availability\n\nThe data will be made available upon publication of the "
    "results.\n",
    # Subjects outside the forms (round 5 of #1120; Basile, 2026-12-17, "Strict, write
    # misses down").
    "# Funding\n\nFunding for the trial is pending.\n",
    *(f"# Funding\n\n{said} details to follow.\n" for said in ("Further", "More", "Grant")),
    *(f"# Competing interests\n\n{said} are pending.\n" for said in (
        "Their disclosures", "All disclosures", "The remaining disclosures",
        "ICMJE disclosure forms")),
    # A possessive before anything but a disclosure or a declaration (round 6 of #1120).
    "# Ethics\n\nThe IRB's approval number is pending.\n",
    "# Funding\n\nAB's grant number is pending.\n",
    "# Funding\n\nPfizer's funding details are pending.\n",
    "# Competing interests\n\nCD's declaration of interests is pending.\n",
])  # fmt: skip
def test_what_the_strict_reading_leaves_unnoted(text: str) -> None:
    """Known gaps: "is pending" and "to follow" only in a sentence that is one of a closed list
    of forms, and data put off only by a future verb before acceptance or publication ending
    its clause (Basile, 2026-12-17, "Strict exact forms"; rounds 3 and 4 of #1120)."""
    assert _noted(text) == []


def test_a_release_to_researchers_who_send_a_proposal_is_read_as_a_promise() -> None:
    """Known gaps: an offer is no promise only on request or where a proposal is approved
    (round 4 of #1120)."""
    text = ("# Data availability\n\nDe-identified participant data will be released to "
            "researchers who provide a methodologically sound proposal.\n")
    assert _noted(text) == [(PROMISED, 3)]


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


@pytest.mark.parametrize("text", [
    "Funding: None.\n\n# 6. Funding\n\nNone.\n",
    "Funding: None.\n\n1 Funding: None.\n",
])  # fmt: skip
def test_a_numbered_heading_or_label_names_its_statement_without_its_number(text: str) -> None:
    """Round 2 of #1120: "6. Funding" and "Funding" are one name."""
    assert _noted(text) == [(TWICE, 3)]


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
