"""The showcase's invented paper (docs/showcase.md), held to what the page says of it.

`audit` finds in the Word file each planted mistake the page says it finds there, and none of
them once they are corrected; the corrected text is the first one with the page's corrections
made. The two mistakes in the references are left out: their findings need `--lookup`, and a
test opens no connection to a registry.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from manuscript_guard.cli import main

SHOWCASE = Path(__file__).resolve().parent.parent / "docs" / "showcase"

#: The numbers of the planted mistakes that are in no output, as each finding's key gives them.
NOT_FOUND = {"1.52", "1.17", "1.97", "1.35", "12.4%", "0.011", "338", "5.64"}
#: The Abstract's numbers from an earlier run, not found where the paper reports its results.
ABSTRACT = {"1.52", "1.17", "1.97"}
#: The planted mistakes whose arithmetic does not hold, and the P value rounded twice that
#: nobody planted, as each finding's key gives them.
DOES_NOT_FIT = {
    "riskratiowas1.35(95%ci1.18to1.98/asymmetric",
    "94of663(12.4%)",
    "338(34.2)",
    "χ2(1)=2.54,p=0.011",
    "5.64/n=13@exemplamine(n=13)",
    "χ2(1)=10.10,p=0.002",
}


def _said(capsys: pytest.CaptureFixture[str], version: str) -> dict[str, set[str]]:
    paper = SHOWCASE / "paper" / f"{version}.docx"
    argv = ["audit", str(paper), "--against", str(SHOWCASE / "results"),
            "--whole-numbers", "Adherence score", "--json"]  # fmt: skip
    assert main(argv) == 0
    found: dict[str, set[str]] = {}
    for finding in json.loads(capsys.readouterr().out)["findings"]:
        found.setdefault(finding["code"], set()).add(finding["key"].split("|")[2])
    return found


def test_the_audit_finds_each_planted_mistake_the_showcase_says_it_finds(
    capsys: pytest.CaptureFixture[str],
) -> None:
    said = _said(capsys, "submitted")
    assert said["not-found"] >= NOT_FOUND
    assert said["abstract-not-found"] >= ABSTRACT
    assert said["does-not-fit"] >= DOES_NOT_FIT


def test_the_corrected_paper_leaves_none_of_them(capsys: pytest.CaptureFixture[str]) -> None:
    said = _said(capsys, "corrected")
    assert not NOT_FOUND & said.get("not-found", set())
    assert not ABSTRACT & said.get("abstract-not-found", set())
    assert "does-not-fit" not in said


def test_the_corrected_text_is_the_first_with_the_corrections_made() -> None:
    spec = importlib.util.spec_from_file_location("showcase_build", SHOWCASE / "paper" / "build.py")
    assert spec is not None and spec.loader is not None
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    submitted = (SHOWCASE / "paper" / "submitted.md").read_bytes().decode("utf-8")
    corrected = (SHOWCASE / "paper" / "corrected.md").read_bytes().decode("utf-8")
    assert build.correct(submitted) == corrected
