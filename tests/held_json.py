"""What `check`, `audit`, `compare`, `build`, `package`, `submit`, `respond`, `review`, `import`,
`checker`, `bind`, `approve`, `sign` and `proof` print with `--json`, held to the schema a front end
is given for it (`capabilities.OUTPUTS`): in every test that has one written, whatever the test is
about, so that a field added is one the schema names; and each finding's code to those the
capabilities document lists, so that none is printed that a front end has no word of. A build, a
package, a `submit`, an import and a `checker` are held to it whether or not they were asked for
`--json`, and to the sentences they printed (`tells_the_same`, `package_tells_the_same`,
`submit_tells_the_same`, `import_tells_the_same`, `checker_tells_the_same`)."""

from __future__ import annotations

import contextlib
import io
import json
import re
from collections.abc import Callable, Iterator
from functools import cache, partial
from itertools import takewhile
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
    """The findings of a report, those of a round, a point, a claim and the letter of `respond`
    among them, those of a round, a reading, a record of comments, what is raised in either and a
    figure of `review`, those of an author of `approve` and of a sign-off of `sign`, and those of a
    guideline and of an item of `checklist`."""
    # `compare` has these two as well, each a text or null.
    letter, comments = said.get("letter"), said.get("comments")
    parts = [one for name in ("rounds", "reviewers", "points", "claims", "readings", "raised",
                              "authors", "sign_offs", "figures", "checklists", "items")
             for one in said.get(name, ())]  # fmt: skip
    parts += [letter] if isinstance(letter, dict) else []
    parts += comments if isinstance(comments, list) else []
    return [*said.get("findings", ()), *(one for part in parts for one in _found(part))]


def unlisted(said: Any) -> list[str]:
    """The codes of `said`'s findings that the capabilities document does not list."""
    codes, prefixes = listed()
    found = {one["code"] for one in _found(said)} - codes
    return sorted(code for code in found if not code.startswith(prefixes))


@cache
def validator(name: str) -> Draft202012Validator:
    # `build`'s refers to `check`'s for a finding, by its address, and `respond`'s to both.
    held = [Resource.from_contents(load_schema(one))
            for one in (*NAMES, "build", "respond", "review-rounds", "review-suggestions",
                        "assistant-proposal")]  # fmt: skip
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


def submit_tells_the_same(said: Any, printed: str, *, raised: bool = False) -> None:
    """The JSON of a `submit` repeats what it printed: a pack where it said one was made, with
    each file that is in the folder; and each line that says what is not in it, and what is left
    to do. Where it `raised` an error, `cli.main` prints it once the `submit` has ended."""
    from manuscript_guard import submit_told

    pack, folded = said["pack"], " ".join(printed.split())
    assert said["emptied"] == (submit_told.EMPTIED in printed), printed
    assert (pack is not None) == ("submission pack: " in printed), printed
    for one in [*said["not_packed"], *said["before_sending"]]:
        says = " ".join(one["says"].removeprefix(submit_told.DECLARE).split())
        assert says in folded, (one, printed)
    if said["error"] is not None and not raised:
        assert " ".join(said["error"]["says"].split()) in folded, (said["error"], printed)
    if pack is None:
        assert not said["ok"] and not said["not_packed"], said
        assert said["earlier_pack"] is None or Path(said["earlier_pack"]).is_dir(), said
        return
    folder = Path(pack["folder"])
    assert said["earlier_pack"] is None and f"submission pack: {folder}" in printed, printed
    there = [path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file()]
    names = [one["name"] for one in pack["files"]]
    assert sorted(names) == sorted(there), (names, there)
    assert pack["checked"] != ("assembled with --skip-checks" in printed), printed
    # Each line under the files is told, as what is not packed or as what is left to do.
    after = printed.partition(f"  {names[-1]}\n")[2]
    told = {one["says"] for one in [*said["not_packed"], *said["before_sending"]]}
    for line in takewhile(str.strip, after.splitlines()):
        assert line.strip() in told, (line, told)


#: How an import says that a paragraph is not applied, each line one of them.
_LEFT = {
    "reworded": re.compile(r"^NOT merged into ", re.MULTILINE),
    "deleted": re.compile(r"^deleted in Word, left in place here: ", re.MULTILINE),
    "moved-and-reworded": re.compile(r"^moved in Word, left in place here: ", re.MULTILINE),
    "joined": re.compile(r"^\d+ paragraphs came back joined into one, ", re.MULTILINE),
    "moved-to-another-section": re.compile(
        r"^(\d+) paragraph\(s\) were moved into a different section", re.MULTILINE),
    "moved-where-lost": re.compile(
        r"^(\d+) paragraph\(s\) were moved where a paragraph would reach", re.MULTILINE),
}  # fmt: skip
_MERGED = re.compile(r"^(?:merging|would merge) into ", re.MULTILINE)
_MOVED = re.compile(r"^(\d+) paragraph\(s\) came back in a different place:", re.MULTILINE)


def _counted(line: re.Pattern[str], printed: str) -> int:
    """How many an import printed: one for each line, or as many as its lines say."""
    return sum(int(found.group(1)) if line.groups else 1 for found in line.finditer(printed))


def import_tells_the_same(said: Any, printed: str) -> None:
    """The JSON of an import repeats what the import printed: as many paragraphs merged, moved
    and left as it printed, each reason in its words, and everything applied where it ended well."""
    from manuscript_guard.import_told import WHY

    folded = " ".join(printed.split())
    sentences = [*(why for one in said["left"] for why in one["why"]), *said["notes"],
                 *([said["refused"]["says"]] if said["refused"] else ())]  # fmt: skip
    # The sentence of one that moved is printed in brackets after it, and its last stop is not.
    unsaid = [one for one in sentences
              if one not in folded and not one.startswith("The .md changed above it")]  # fmt: skip
    assert unsaid == [], (unsaid, printed)
    kinds = [one["kind"] for one in said["left"]]
    for kind, line in _LEFT.items():
        assert kinds.count(kind) == _counted(line, printed), (kind, printed)
    for kind, why in WHY.items():
        assert (kind in kinds) == (" ".join(why.split()) in folded), (kind, printed)
    merged = [one for one in said["changes"] if one["now"] != one["was"]]
    assert len(merged) == _counted(_MERGED, printed), (said["changes"], printed)
    assert sum(one["moved"] for one in said["changes"]) == _counted(_MOVED, printed), printed
    assert len(said["comments"]) == printed.count("\ncomment from "), printed
    assert bool(said["changes"]) == bool(said["files"]), said
    unfiled = any(one["refused"] for one in said["records"])
    left = bool(said["refused"] or said["left"] or unfiled)
    # What is not filed is in a record that says so, in a revision round, or in a note.
    noted = any("not filed" in one for one in said["notes"])
    to_file = [one for one in said["comments"] if one["round"] is None]
    assert not to_file or said["records"] or noted, (said["comments"], printed)
    if said["ok"]:
        assert not left and (said["applied"] or not said["changes"]), said
    else:
        assert left or said["changes"] or noted, (said, printed)


def package_tells_the_same(said: Any, printed: str) -> None:
    """The JSON of a package repeats what `package` printed: each file it listed, in or out, with
    its reason, no more and none missing; that it wrote one only where it said so, and where; and
    each other sentence as it was printed."""
    lines = printed.splitlines()
    if said["dry_run"] and said["name"] is not None:
        into = [line for line in lines if line.startswith("  in   ")]
        out = [line for line in lines if line.startswith("  out  ")]
        # The last of the first says the two files the package is listed in.
        assert [re.split(r" {2,}", line.strip(), maxsplit=2)[1:] for line in into[:-1]] == [
            [one["path"], one["why"]] for one in said["files"]], printed  # fmt: skip
        assert out == [f"  out  {one['path']}  {one['why']}" for one in said["withheld"]], printed
    assert said["written"] == ("Nothing has been uploaded" in printed), printed
    if said["written"]:
        assert Path(said["folder"]).is_dir() and Path(said["archive"]).is_file(), said
        assert f"{len(said['files']) + 2} files, " in printed, printed
        assert Path(said["archive"]).name in printed, printed
    else:
        # A dry run ends well only where nothing stops the package.
        failing = [one for one in said["findings"] if one["severity"] == "fail"]
        assert said["ok"] == (said["dry_run"] and said["error"] is None and not failing), said
    # What `cli.main` says of an error is printed once this has ended.
    raised = said["error"] and said["error"]["code"] in (
        "project", "in-confidence", "not-written", "unexpected")  # fmt: skip
    sentences = [*said["root_citation"], *([said["error"]["says"]] if said["error"] else ())]
    assert raised or [one for one in sentences if one not in printed] == [], (said, printed)
    away = {one["path"] for one in said["withheld"]}
    for one in said["inputs"]:
        assert one["included"] == (one["path"] not in away), one
        assert not (one["included"] and one["code"] == "restricted"), one


def _package_as_printed(answered: Callable[..., int], args: Any, command: Any) -> int:
    """`package_told.answered`, whose package is held to its schema and to what it printed."""
    from manuscript_guard import package_told

    seen: list[Any] = []

    def watched(args: Any, told: Any) -> int:
        seen.append(told)
        return command(args, told)

    with _kept() as kept:
        try:
            return answered(args, watched)
        finally:
            for told in seen:
                if told.status is not None:
                    package_tells_the_same(held("packaging", package_told.as_json(told)),
                                           kept.getvalue())  # fmt: skip


@contextlib.contextmanager
def _import_as_printed(recording: Callable[..., Any], *args: Any, **kwargs: Any) -> Iterator[Any]:
    """`import_told.recording`, whose import is held to its schema and to what it printed."""
    from manuscript_guard import import_told

    with _kept() as kept, recording(*args, **kwargs) as told:
        yield told
    if told.status not in (None, 2):
        import_tells_the_same(held("import", import_told.as_json(told)), kept.getvalue())


def checker_tells_the_same(verb: str, said: Any, printed: str) -> None:
    """The JSON of a `checker` repeats what it printed: why it stopped; the pages it wrote; whose
    each file is, how many answers of each kind it has and what is filed; and who flagged what."""
    refused = said["refused"]
    assert not (refused and said["ok"]), said
    if refused:
        assert " ".join(refused["says"].split()) in " ".join(printed.split()), (refused, printed)
    if verb == "build":
        wrote = re.findall(r"^wrote (.+) \(\d+ kB\)$", printed, re.MULTILINE)
        assert [Path(one["path"]).name for one in said["pages"]] == [
            Path(one).name for one in wrote], printed  # fmt: skip
        assert all(Path(one["path"]).is_file() for one in said["pages"]), said
        assert said["for_coauthors_only"] == ("is for the co-authors only" in printed), printed
    elif verb == "import" and refused:
        assert said["written"] is False or refused["code"] == "not-written", said
    elif verb == "import":
        from manuscript_guard.text.shown import unbroken

        whose = r"^(\S.*?): (\d+) decision\(s\) (?:to record|recorded) for (.+) \((.+)\)$"
        lines = re.findall(whose, printed, re.MULTILINE)
        assert [(Path(one["file"]).name, str(one["counts"]["counts"]), unbroken(one["by"]),
                 one["page"] is None) for one in said["files"]] == [
            (name, number, by, "claimed: " in marks) for name, number, by, marks in lines
        ], (said, printed)  # fmt: skip
        for one in said["files"]:
            assert sum(one["counts"].values()) == len(one["answers"]), one
            assert all(unbroken(answer["title"]) in printed for answer in one["answers"]
                       if answer["became"] not in ("counts", "already")), printed  # fmt: skip
            for answer in one["answers"]:
                if (counted := answer["replaces"]) is not None:
                    assert answer["became"] == "counts", answer
                    assert (f"in the place of their [{counted['status']}] of "
                            f"{unbroken(counted['at'] or 'no date')}: {unbroken(answer['title'])}"
                            ) in printed, (answer, printed)  # fmt: skip
            if (given := one["approval"]) is not None:
                line = next(line for line in printed.splitlines()
                            if f"their approval of {given['at']} " in line
                            and unbroken(given["why"] or "") in line)  # fmt: skip
                wrote = given["became"] in ("approves", "earlier")
                assert wrote == (given["why"] is None), given
                assert (" not recorded: " in line) == (given["became"] == "not-recorded"), line
                assert ("of an earlier version" in line) == (given["became"] == "earlier"), line
                assert not wrote or Path(given["file"]).name in line, (given, line)
        added = any(one["counts"][kind] for one in said["files"]
                    for kind in ("counts", "changed", "gone")) or any(
            one["approval"] and one["approval"]["became"] in ("approves", "earlier")
            or any(filing["filed"] for filing in one["comments"]) for one in said["files"])
        lost = any(one["counts"]["not-recorded"]
                   or one["approval"] and one["approval"]["became"] == "not-recorded"
                   or any(filing["refused"] for filing in one["comments"]) for one in said["files"])
        assert said["written"] == ("this was a look" not in printed and (added or not lost)), said
    elif verb == "status" and not refused:
        assert (f"{said['counts']['items']} item(s); {said['counts']['outstanding']} nobody has "
                "answered") in printed, printed  # fmt: skip
        for one in said["flags"]:
            assert f"[{one['status']}] {one['by']}" in printed, (one, printed)


@contextlib.contextmanager
def _checker_as_printed(recording: Callable[..., Any], verb: str) -> Iterator[Any]:
    """`checking.told.recording`, whose command is held to its schema and to what it printed."""
    from manuscript_guard.checking import told

    with _kept() as kept, recording(verb) as said:
        yield said
    if verb in told.VERBS:
        checker_tells_the_same(verb, held(f"checker-{verb}", told.as_json(said)), kept.getvalue())


@contextlib.contextmanager
def _kept() -> Iterator[io.StringIO]:
    """What is printed inside, on either stream, which it still reaches."""
    import sys

    kept = io.StringIO()
    out = sys.stdout and _Twice(sys.stdout, kept)
    err = sys.stderr and _Twice(sys.stderr, kept)
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        yield kept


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
    from manuscript_guard import build_told

    with _kept() as kept, recording() as told:
        try:
            yield told
        finally:
            if told.status is not None:
                tells_the_same(held("build", build_told.as_json(told)), kept.getvalue())


@contextlib.contextmanager
def _submit_as_printed(recording: Callable[..., Any]) -> Iterator[Any]:
    """`submit_told.recording`, whose `submit` is held to its schema and to what it printed."""
    from manuscript_guard import submit_told
    from manuscript_guard.confidential import Confidential

    raised = False
    with _kept() as kept, recording() as told:
        try:
            yield told
        except (Exception, Confidential):
            raised = True
            raise
        finally:
            if told.status is not None:
                said = submit_told.as_json(told)
                # Its sentences, and not the object itself, which holds every one of them.
                printed = kept.getvalue().replace(said, "")
                submit_tells_the_same(held("submit", said), printed, raised=raised)


def hold(patch: pytest.MonkeyPatch) -> None:
    """Hold each report written from here on to its schema."""
    from manuscript_guard import (
        approvals_told,
        bind_told,
        build_told,
        covering_told,
        findings,
        import_told,
        journal_told,
        pack_told,
        package_told,
        sign_offs_told,
        submit_told,
    )
    from manuscript_guard import review_told as reviewed
    from manuscript_guard.answering import told as answered
    from manuscript_guard.answering.finding import Answered
    from manuscript_guard.auditing import editor
    from manuscript_guard.auditing import report as audited
    from manuscript_guard.checking import told as checking
    from manuscript_guard.comparing import report as compared
    from manuscript_guard.proof import report as proofed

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
    patch.setattr(submit_told, "recording", partial(_submit_as_printed, submit_told.recording))
    patch.setattr(import_told, "recording", partial(_import_as_printed, import_told.recording))
    patch.setattr(checking, "recording", partial(_checker_as_printed, checking.recording))
    patch.setattr(package_told, "answered", partial(_package_as_printed, package_told.answered))
    patch.setattr(bind_told, "as_json", holding("bind", bind_told.as_json))
    patch.setattr(audited, "as_json", holding("audit", audited.as_json))
    patch.setattr(editor, "as_json", holding("audit", editor.as_json))
    from manuscript_guard import checklist_told

    patch.setattr(checklist_told, "as_json", holding("checklist", checklist_told.as_json))
    patch.setattr(compared, "as_json", holding("compare", compared.as_json))
    patch.setattr(answered, "as_json", holding("respond", answered.as_json))
    patch.setattr(proofed, "as_json", holding("proof", proofed.as_json))
    patch.setattr(proofed, "refused", holding("proof", proofed.refused))
    patch.setattr(reviewed, "as_json", holding("review-rounds", reviewed.as_json))
    patch.setattr(Answered, "as_json", holding("review-answer", Answered.as_json))
    from manuscript_guard.panel.composed import Composed

    patch.setattr(Composed, "as_json", holding("review-panel", Composed.as_json))
    from manuscript_guard import figures_told

    patch.setattr(figures_told, "as_json", holding("figures", figures_told.as_json))
    patch.setattr(approvals_told, "as_json", holding("approve", approvals_told.as_json))
    patch.setattr(sign_offs_told, "as_json", holding("sign", sign_offs_told.as_json))
    patch.setattr(pack_told, "as_json", holding("submit-made", pack_told.as_json))
    patch.setattr(covering_told, "as_json", holding("covering-letter", covering_told.as_json))
    from manuscript_guard import suggestions_told

    patch.setattr(suggestions_told, "as_json",
                  holding("review-suggestions", suggestions_told.as_json))  # fmt: skip
    # `journal --json`: the rules of the target journal's profile, or with `--propose --dry-run`
    # what would be sent of its pages.
    of_a_journal = {name: holding(name, journal_told.as_json)
                    for name in ("journal-rules", "journal-sending")}  # fmt: skip
    patch.setattr(journal_told, "as_json", lambda told: of_a_journal[
        "journal-sending" if told.says is not None and told.status == 0 else "journal-rules"
    ](told))  # fmt: skip
