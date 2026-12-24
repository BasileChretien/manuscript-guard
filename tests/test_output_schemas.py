"""The schemas of what `check`, `audit` and `compare` print with `--json`, which `serve` gives a
front end (docs/serve.md). Every report the rest of the suite has them write is held to these as
well (tests/held_json.py); here is what each prints of its own, and that a schema notices."""

from __future__ import annotations

import copy
import json
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from held_json import NAMES, held, validator

from manuscript_guard import policy
from manuscript_guard.auditing import editor
from manuscript_guard.cli import main
from manuscript_guard.comparing import report as compared
from manuscript_guard.contracts._schema import load_schema
from manuscript_guard.serve import capabilities

PAPER = """# Abstract

We studied 412 patients, of whom 37 (9.0%) had an event (HR 1.52, 95% CI 1.10 to 2.10).

# Methods

The DVT rate was taken from XYZ records {sample}.

# Results

Of 412 patients, 40 (9.7%) had an event, t(29) = 2.05, p = 0.20.

| Group | n | % |
|---|---|---|
| A | 200 | 50 |
| B | 210 | 50 |
| Total | 412 | 100 |

# References

1. Smith J. A trial of a drug. Lancet. 2019;1:1-2. doi:10.1016/S0140-6736(19)00001-1
2. Unknown thing, no year.
"""


def _printed(capsys, *line: object) -> tuple[int, str]:
    capsys.readouterr()
    code = main([str(one) for one in line])
    return code, capsys.readouterr().out


@pytest.fixture
def paper(tmp_path: Path) -> Path:
    path = tmp_path / "paper.md"
    path.write_text(PAPER, encoding="utf-8")
    return path


def test_each_command_names_its_schema() -> None:
    for name in NAMES:
        assert capabilities.OUTPUTS[name] == (name,)
        assert load_schema(name)["$id"].endswith(f"/{name}/1")


# ----------------------------------------------------------------------------- what is printed


def test_check_prints_what_its_schema_says(project: Path, capsys) -> None:
    main_text = project / "manuscript" / "main.md"
    main_text.write_text(main_text.read_text(encoding="utf-8")
                         + "\nA stray 7.31 and an XYZ level.\n", encoding="utf-8")  # fmt: skip
    code, printed = _printed(capsys, "check", project, "--json")
    said = held("check", printed)
    assert code == 1 and not said["ok"]
    assert {"stage", "assurance"} <= set(said)
    assert any("said" in one for one in said["findings"])


def test_audit_prints_what_its_schema_says(paper: Path, tmp_path: Path, capsys) -> None:
    outputs = tmp_path / "out.json"
    outputs.write_text(json.dumps({"n": 412, "events": 37, "hr": 1.524}), encoding="utf-8")
    said = held("audit", _printed(capsys, "audit", paper, "--json")[1])
    assert not said["compared"] and said["what_a_match_is_worth"] is None
    said = held("audit", _printed(capsys, "audit", paper, "--against", outputs, "--json")[1])
    assert said["compared"] and said["what_a_match_is_worth"]["verdict"]
    said = held("audit", _printed(capsys, "audit", paper, "--editor", "--json")[1])
    assert set(said["editor"]["parts"]) == {key for key, _title in editor.PARTS}
    assert all({"part", "kind"} <= set(one) for one in said["findings"])


def test_a_package_read_alone_is_said_in_a_shape_of_its_own(tmp_path: Path, capsys) -> None:
    from test_audit_package import small_package

    said = held("audit", _printed(capsys, "audit", "--package", small_package(tmp_path),
                                  "--json")[1])  # fmt: skip
    assert "package_said" in said and "what_a_match_is_worth" not in said


def test_compare_prints_what_its_schema_says(paper: Path, tmp_path: Path, capsys) -> None:
    revised = tmp_path / "revised.md"
    revised.write_text(PAPER.replace("37 (9.0%)", "41 (10.0%)"), encoding="utf-8")
    code, printed = _printed(capsys, "compare", paper, revised, "--json")
    said = held("compare", printed)
    assert code == 0 and said["findings"] and said["letter"] is None
    marks = {one["mark"] for one in said["findings"]}
    assert marks <= {compared.NEW_IN_V2, compared.STOOD_IN_V1, None} and len(marks) > 1
    # A question of v2's audit is one here too: `compare` said `false` of every finding.
    alone = json.loads(_printed(capsys, "audit", revised, "--json")[1])
    asked = {one["code"] for one in alone["findings"] if one["question"]}
    assert asked and asked == {one["code"] for one in said["findings"] if one["question"]}


@pytest.mark.parametrize("name", ["audit", "compare"])
def test_what_cannot_be_read_is_said_in_a_shape_of_its_own(
    name: str, paper: Path, tmp_path: Path, capsys
) -> None:
    absent = tmp_path / "absent.md"
    line = [name, absent] if name == "audit" else [name, paper, absent]
    code, printed = _printed(capsys, *line, "--json")
    said = held(name, printed)
    assert code == 2 and set(said) == {"ok", "error", "details"} and not said["ok"]


@pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")
def test_a_place_in_a_word_document_is_a_heading_and_a_paragraph(tmp_path: Path, capsys) -> None:
    from test_audit import heading, make_docx, para

    document = tmp_path / "paper.docx"
    make_docx(document, heading("Results") + para("A total of 12 of 40 patients (31.0%) left."))
    said = held("audit", _printed(capsys, "audit", document, "--json")[1])
    assert any({"heading", "paragraph"} <= set(one) for one in said["findings"]), said["findings"]


# ------------------------------------------------------------------------ what a schema notices


def _reports(paper: Path, project: Path, tmp_path: Path, capsys) -> Iterator[tuple[str, Any]]:
    revised = tmp_path / "revised.md"
    revised.write_text(PAPER.replace("37 (9.0%)", "41 (10.0%)"), encoding="utf-8")
    yield "check", json.loads(_printed(capsys, "check", project, "--json")[1])
    yield "audit", json.loads(_printed(capsys, "audit", paper, "--json")[1])
    yield "compare", json.loads(_printed(capsys, "compare", paper, revised, "--json")[1])


def test_a_field_added_lost_or_of_another_type_is_noticed(
    paper: Path, project: Path, tmp_path: Path, capsys
) -> None:
    """At the top and in a finding: the schema a front end reads by is no looser than what is
    printed. What a finding has only sometimes may be missing, and is typed where it is there."""
    seldom = {"question", "said", "key_from", "page", "printed_line", "heading", "paragraph",
              "forms", "entries", "passed_over", "passed_over_by"}  # fmt: skip
    for name, said in _reports(paper, project, tmp_path, capsys):
        fits = validator(name).is_valid
        assert fits(said) and said["findings"], name

        def broken(where: Any, field: str, value: Any, said: Any = said) -> Any:
            wrong = copy.deepcopy(said)
            inside = wrong["findings"][0] if where else wrong
            if value is None:
                del inside[field]
            else:
                inside[field] = value
            return wrong

        for where, inside in ((False, said), (True, said["findings"][0])):
            assert not fits(broken(where, "surprise", 1)), name
            for field in inside:
                assert not fits(broken(where, field, {"no": ["such"]})), (name, field)
                if not (where and field in seldom):
                    assert not fits(broken(where, field, None)), (name, field)


def test_what_the_three_schemas_share_is_written_alike() -> None:
    """A front end reads a finding of any of them with the same code."""
    first, *others = (load_schema(name)["$defs"] for name in NAMES)
    for other in others:
        both = first.keys() & other.keys()
        assert {"severity", "said", "made", "value", "counts", "form"} <= both
        for name in both - {"finding"}:
            assert other[name] == first[name], name


def test_the_fixed_lists_are_the_engine_s() -> None:
    check, audit, compare = (load_schema(name) for name in ("check", "audit", "compare"))
    assert check["properties"]["stage"]["enum"] == list(policy.STAGES)
    finding = audit["$defs"]["finding"]["properties"]
    assert finding["part"]["enum"] == [*(key for key, _title in editor.PARTS), editor.SUMMARY]
    assert {kind.part for kind in editor.KINDS} == set(finding["part"]["enum"])
    mark = compare["$defs"]["finding"]["properties"]["mark"]["enum"]
    assert mark == [compared.NEW_IN_V2, compared.STOOD_IN_V1, None]
