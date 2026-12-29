"""What `check`, `audit`, `compare`, `build` and `respond` print with `--json`, held to the
schema a front end is given for it (`capabilities.OUTPUTS`): in every test that has one
written, whatever the test is about, so that a field added is one the schema names; and each
finding's code to those the capabilities document lists, so that none is printed that a front
end has no word of. A build is held to it whether or not it was asked for `--json`, and to the
sentences it printed (`tells_the_same`)."""

from __future__ import annotations

import contextlib
import io
import json
import re
from collections.abc import Callable, Iterator
from functools import cache
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from jsonschema.exceptions import best_match
from referencing import Registry, Resource

from manuscript_guard.contracts._schema import load_schema

#: The commands whose `--json` a schema of their own name describes.
NAMES = ("audit", "check", "compare")


@cache
def listed() -> tuple[frozenset[str], tuple[str, ...]]:
    """The codes the document lists, and the starts of those made as the engine runs."""
    from manuscript_guard.serve.capabilities import codes_file

    derived = json.loads(codes_file().read_text(encoding="utf-8"))
    return frozenset(derived["codes"]), tuple(derived["prefixes"])


def _found(said: Any) -> list[dict]:
    """The findings of a report, those of a round, a point and a claim of `respond` among them."""
    parts = [*said.get("rounds", ()), *said.get("reviewers", ()), *said.get("points", ()),
             *said.get("claims", ())]  # fmt: skip
    return [*said.get("findings", ()), *(one for part in parts for one in _found(part))]


def unlisted(said: Any) -> list[str]:
    """The codes of `said`'s findings that the capabilities document does not list."""
    codes, prefixes = listed()
    found = {one["code"] for one in _found(said)} - codes
    return sorted(code for code in found if not code.startswith(prefixes))


@cache
def validator(name: str) -> Draft202012Validator:
    # `build`'s refers to `check`'s for a finding, by its address.
    held = [Resource.from_contents(load_schema(one)) for one in (*NAMES, "build", "respond")]
    return Draft202012Validator(load_schema(name), registry=held @ Registry())


#: The routes a finding of an audited paper may have: no project holds it, so no command that
#: acts on one; and the skill whose first step asks whether the paper came in confidence.
_AUDITED = (None, *({"skill": "paper-audit", "command": None, "who": who}
                    for who in ("agent", "author")))  # fmt: skip


def misrouted(name: str, said: Any) -> list[str]:
    """The codes of an audit's or a comparison's findings that send someone to work on the paper
    as if it were a project's, or, in a comparison, to work on it at all."""
    if name not in ("audit", "compare"):
        return []
    may = _AUDITED if name == "audit" else (None,)
    return sorted({one["code"] for one in said.get("findings", ()) if one["route"] not in may})


def held(name: str, printed: str) -> Any:
    """What is `printed`, read, where the schema of `name` describes it."""
    said = json.loads(printed)
    wrong = best_match(validator(name).iter_errors(said))
    assert wrong is None, (
        f"{name} --json is not what {name}.schema.json says, at {wrong.json_path}: "
        f"{wrong.message[:600]}")  # fmt: skip
    assert unlisted(said) == [], (
        f"{unlisted(said)}: "
        f"{name} --json gives a code src/manuscript_guard/data/finding_codes.json does not list: "
        "run python tools/finding_codes.py, and where the source gives the code in a way that "
        "file's walk does not read, teach it the way or give the code in another")
    assert misrouted(name, said) == [], (
        f"{name} --json gives a finding a route that does not fit a paper no project holds "
        "(guide.routes.audited_route)")  # fmt: skip
    return said


#: What a build prints of a paper that is not to be sent as it is.
_UNSENDABLE = re.compile(r"do not send|before sending it anywhere|fails at submission|did not "
                         r"build|not built|not building|LaTeX left the .* undefined")  # fmt: skip
#: The reasons `--json` gives that the build prints no sentence of: it stopped, which it says
#: of what stopped it; it made the annotated copy alone, whose name and legend say it; the paper
#: has gone since; or it made a PDF, which it does not read for names.
_UNSAID = {"stopped", "annotated-copy", "no-paper", "names-not-read"}
#: The file a line says was made. A marked-up copy is named from the project's folder.
_MADE = re.compile(r"^(?:(?:built|wrote) (.+?\.\w+)(?= \(|$)|marked up (.+?\.\w+) against "
                   r"|the LaTeX source: (.+)$)", re.MULTILINE)  # fmt: skip


def _unprinted(says: str) -> bool:
    """The two sentences a build prints of the paper and not of what goes with it: that Zotero is
    to refresh the citations, where the supplement alone has any; and what LaTeX left undefined,
    in a box that is a file of its own."""
    from manuscript_guard import build_told

    return says == build_told.TO_REFRESH or says.endswith(build_told.IN_A_BOX)


def tells_the_same(said: Any, printed: str) -> None:
    """The JSON of a build repeats what the build printed: never that a paper may be sent where
    it said not to; each reason as it was printed; and the files it printed, no more and none
    missing."""
    if said["sendable"]:
        assert not _UNSENDABLE.search(printed), f"sendable, and it printed: {printed}"
        assert said["ok"] and said["error"] is None and not said["not_sendable"], said
        assert not [one for one in said["findings"] if one["severity"] == "fail"], said
    else:
        assert said["not_sendable"], "not sendable, for no reason"
    for one in [*said["not_sendable"], *said["before_sending"]]:
        assert (one["code"] in _UNSAID or one["says"] in printed or _unprinted(one["says"])), (
            one, printed)  # fmt: skip
    for one in said["built"]:
        # A box is written with the paper, and printed after the supplement: a build that stops
        # there has made it and not said so.
        unsaid = one.get("kind") == "box" and said["error"] is not None
        assert Path(one["path"]).exists(), one
        assert unsaid or Path(one["path"]).name in printed, (one, printed)
    # Each copy of a file someone changed, as it was said: no more, and none missing.
    kept = [one["says"] for one in said["kept"]]
    assert kept == [line for line in printed.splitlines() if line.startswith("kept ")], printed
    for one in said["kept"]:
        assert Path(one["copy"]).is_file() and Path(one["copy"]).name in one["says"], one
    told = {Path(one["path"]).name for one in said["built"]}
    for made, marked, folder in _MADE.findall(printed):
        path = Path(made or marked or folder)
        gone = not marked and not path.exists()
        assert path.name in told or gone, f"made, and not told: {path}"


class _Twice(io.TextIOBase):
    """A stream that also keeps what is written to it."""

    def __init__(self, stream: Any, kept: io.StringIO) -> None:
        self._stream, self._kept = stream, kept

    def write(self, text: str) -> int:
        self._kept.write(text)
        return self._stream.write(text)

    def flush(self) -> None:
        self._stream.flush()


@contextlib.contextmanager
def _told_as_printed(recording: Callable[..., Any]) -> Iterator[Any]:
    """`build_told.recording`, whose build is held to its schema and to what it printed."""
    import sys

    from manuscript_guard import build_told

    kept = io.StringIO()
    out = sys.stdout and _Twice(sys.stdout, kept)
    err = sys.stderr and _Twice(sys.stderr, kept)
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), recording() as told:
        try:
            yield told
        finally:
            if told.status is not None:
                tells_the_same(held("build", build_told.as_json(told)), kept.getvalue())


def hold(patch: pytest.MonkeyPatch) -> None:
    """Hold each report written from here on to its schema."""
    from manuscript_guard import build_told, findings
    from manuscript_guard.answering import told as answered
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
                decided: dict | None = None, left_out: Any = None) -> str:  # fmt: skip
        # `check` always says both, which other callers leave out: the rest is `check`'s.
        said = held("check", write_check(report, stage=stage or "design",
                                         assurance=assurance or [], decided=decided,
                                         left_out=left_out))  # fmt: skip
        if decided is not None:
            Draft202012Validator(load_schema("next")).validate(said["next"])
        return write_check(report, stage=stage, assurance=assurance, decided=decided,
                           left_out=left_out)  # fmt: skip

    patch.setattr(findings.Report, "to_json", checked)
    recording = build_told.recording
    patch.setattr(build_told, "recording", lambda: _told_as_printed(recording))
    patch.setattr(audited, "as_json", holding("audit", audited.as_json))
    patch.setattr(editor, "as_json", holding("audit", editor.as_json))
    patch.setattr(compared, "as_json", holding("compare", compared.as_json))
    patch.setattr(answered, "as_json", holding("respond", answered.as_json))
