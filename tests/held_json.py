"""What `check`, `audit` and `compare` print with `--json`, held to the schema a front end is
given for it (`capabilities.OUTPUTS`): in every test that has one written, whatever the test is
about, so that a field added is one the schema names."""

from __future__ import annotations

import json
from collections.abc import Callable
from functools import cache
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from jsonschema.exceptions import best_match

from manuscript_guard.contracts._schema import load_schema

#: The commands whose `--json` a schema of their own name describes.
NAMES = ("audit", "check", "compare")


@cache
def validator(name: str) -> Draft202012Validator:
    return Draft202012Validator(load_schema(name))


def held(name: str, printed: str) -> Any:
    """What is `printed`, read, where the schema of `name` describes it."""
    said = json.loads(printed)
    wrong = best_match(validator(name).iter_errors(said))
    assert wrong is None, (
        f"{name} --json is not what {name}.schema.json says, at {wrong.json_path}: "
        f"{wrong.message[:600]}")  # fmt: skip
    return said


def hold(patch: pytest.MonkeyPatch) -> None:
    """Hold each report written from here on to its schema."""
    from manuscript_guard import findings
    from manuscript_guard.auditing import editor
    from manuscript_guard.auditing import report as audited
    from manuscript_guard.comparing import report as compared

    def holding(name: str, write: Callable[..., str]) -> Callable[..., str]:
        def written(*args: Any, **kwargs: Any) -> str:
            printed = write(*args, **kwargs)
            held(name, printed)
            return printed

        return written

    write_check = findings.Report.to_json

    def checked(report: Any, *, stage: str | None = None, assurance: list[str] | None = None,
                decided: dict | None = None) -> str:  # fmt: skip
        # `check` always says both, which other callers leave out: the rest is `check`'s.
        said = held("check", write_check(report, stage=stage or "design",
                                         assurance=assurance or [], decided=decided))  # fmt: skip
        if decided is not None:
            Draft202012Validator(load_schema("next")).validate(said["next"])
        return write_check(report, stage=stage, assurance=assurance, decided=decided)

    patch.setattr(findings.Report, "to_json", checked)
    patch.setattr(audited, "as_json", holding("audit", audited.as_json))
    patch.setattr(editor, "as_json", holding("audit", editor.as_json))
    patch.setattr(compared, "as_json", holding("compare", compared.as_json))
